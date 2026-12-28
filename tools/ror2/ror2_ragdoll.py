"""Ragdoll/hurtbox source for an extracted Risk of Rain 2 model (input of NrTool nr-ragdoll, same layout as
tools/convert/sekiro_ragdoll_export.py output).

    tools/.venv/Scripts/python.exe tools/ror2/ror2_ragdoll.py extracted/ror2/<key> <out.json>

RoR2 hurtboxes are boxes/spheres/capsules on a few bones with Unity physics; Nightreign needs one capsule body per
ragdoll bone (these bodies are what weapons hit while alive). Bodies are fitted to the skinned mesh: every bone that
carries a meaningful share of the skin weights gets a capsule along the principal axis of its own vertices (bone
space, bind pose), placed at the bone's reference (rest) pose. Ragdoll bones coincide with animation bones, so both
skeleton mappers are identity mappings.
"""
import json
from pathlib import Path
import sys

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import ror2_unity as u  # noqa: E402

MAX_BODIES = 28


def worlds(bones, key_t="t", key_r="r", key_s="s"):
    out = []
    for b in bones:
        local = u.trs(b[key_t][:3], b[key_r], b[key_s][:3])
        out.append(local if b["parent"] < 0 else out[b["parent"]] @ local)
    return out


def build(src, out_path, min_share=0.012, max_bodies=MAX_BODIES, low_band=0.0, low_max=0):
    """low_band > 0 (MHW, 2026-12-14): bones whose own vertices sit in the lowest low_band of the mesh height (legs,
    feet, a low tail) are taken first, up to low_max - the weight ranking alone left every MHW monster without leg
    capsules (feet / shins are 0.5-1 % of the skin weight each; owner: "legs need a hitbox for me to damage")."""
    src = Path(src)
    model = json.loads((src / "model.json").read_text())
    skeleton = json.loads((src / "skeleton.json").read_text())["bones"]
    nodes = model["nodes"]
    bind = worlds([{"t": n["t"], "r": n["q"], "s": n["s"], "parent": n["parent"]} for n in nodes])
    rest = worlds(skeleton)
    n_bones = len(skeleton)
    weight = np.zeros(n_bones)
    pts = {i: [] for i in range(n_bones)}
    for me in model["meshes"]:
        P = np.array(me["positions"])
        for v, (ix, ws) in enumerate(zip(me["bone_indices"], me["bone_weights"])):
            for i, w in zip(ix, ws):
                if w > 0 and i < n_bones:
                    weight[i] += w
                    if w >= 0.5:
                        pts[i].append(P[v])
    total = weight.sum()
    order = [i for i in np.argsort(-weight) if weight[i] >= min_share * total and len(pts[i]) >= 12 and i > 0]
    if low_band > 0 and order:
        ys = np.array([p[1] for me in model["meshes"] for p in me["positions"]])
        cut = ys.min() + low_band * (ys.max() - ys.min())
        low = [i for i in order if float(np.mean(np.array(pts[i])[:, 1])) < cut][:low_max]
        order = low + [i for i in order if i not in low]
    order = order[:max_bodies]
    chosen = set(order)
    parents = [b["parent"] for b in skeleton]

    def ragdoll_parent(i):
        p = parents[i]
        while p >= 0 and p not in chosen:
            p = parents[p]
        return p
    roots = [i for i in chosen if ragdoll_parent(i) < 0]
    if len(roots) > 1:  # one ragdoll root: their deepest common ancestor (or the first skeleton child of Master)
        chains = []
        for r in roots:
            c, p = [], r
            while p >= 0:
                c.append(p)
                p = parents[p]
            chains.append(c[::-1])
        common = 0
        for k in range(min(map(len, chains))):
            if len({c[k] for c in chains}) == 1:
                common = chains[0][k]
        if common == 0:
            common = next(i for i in range(1, n_bones) if parents[i] == 0)
        chosen.add(common)
        pts.setdefault(common, [])
    ordered = [i for i in range(n_bones) if i in chosen]  # parents before children
    index = {b: k for k, b in enumerate(ordered)}
    rag_bones, bodies = [], []
    height = max((p[1] for me in model["meshes"] for p in me["positions"]), default=1.8)
    total_mass = 80.0 * max(0.3, height / 1.8) ** 3
    volumes = []
    for b in ordered:
        rp = ragdoll_parent(b)
        local = rest[b] if rp < 0 else np.linalg.inv(rest[rp]) @ rest[b]
        t, q, s = u.decompose(local)
        rag_bones.append({"name": f"Ragdoll_{skeleton[b]['name']}", "parent": index[rp] if rp >= 0 else -1,
                          "t": [*map(float, t), 1.0], "r": list(map(float, q)), "s": [*map(float, s), 1.0]})
        P = np.array(pts.get(b) or [bind[b][:3, 3]])
        inv = np.linalg.inv(bind[b])
        L = (np.c_[P, np.ones(len(P))] @ inv.T)[:, :3]   # bone space (bind)
        c = L.mean(0)
        if len(L) >= 3:
            _, _, vt = np.linalg.svd(L - c, full_matrices=False)
            axis = vt[0]
        else:
            axis = np.array([0.0, 1.0, 0.0])
        proj = (L - c) @ axis
        perp = np.linalg.norm((L - c) - np.outer(proj, axis), axis=1)
        radius = float(np.clip(np.percentile(perp, 70) if len(perp) else 0.1, 0.04, 3.0))
        if height < 1.2:
            # rat-sized bodies (Beetle, 0.55 m): 4-10 cm capsules a hand's height off the floor were never struck by
            # player swings ("cant attack it", 2026-10-12) - at least 30 % of the body height
            radius = max(radius, 0.3 * height)
        lo, hi = float(np.percentile(proj, 5)) if len(proj) else 0.0, float(np.percentile(proj, 95)) if len(proj) else 0.0
        half = max(0.0, (hi - lo) / 2 - radius)
        mid = c + axis * (lo + hi) / 2
        a, bb = mid - axis * half, mid + axis * half
        rt, rq, _ = u.decompose(rest[b])
        volumes.append(np.pi * radius ** 2 * (2 * half + 4 / 3 * radius))
        bodies.append({"name": rag_bones[-1]["name"], "bone": index[b], "position": list(map(float, rt)), "orientation": list(map(float, rq)),
                       "a": list(map(float, a)), "b": list(map(float, bb)), "radius": radius, "mass": 0.0,
                       "source_shape": "hknpCapsuleShape", "geometry_approximation": "fitted to skinned vertices (RoR2 has no ragdoll)"})
    vol = sum(volumes) or 1.0
    for body, v in zip(bodies, volumes):
        body["mass"] = body["source_mass_override"] = round(max(1.0, total_mass * v / vol), 3)
    ident = {"t": [0.0, 0.0, 0.0, 0.0], "r": [0.0, 0.0, 0.0, 1.0], "s": [1.0, 1.0, 1.0, 0.0]}
    mappers = [
        {"skeletonA": skeleton[0]["name"], "skeletonB": rag_bones[0]["name"], "mappingType": 0, "keepUnmappedLocal": True,
         "unmapped": [], "simple": [{"a": b, "b": index[b], **ident} for b in ordered], "chain": [], "extracted": ident},
        {"skeletonA": rag_bones[0]["name"], "skeletonB": skeleton[0]["name"], "mappingType": 0, "keepUnmappedLocal": True,
         "unmapped": [i for i in range(n_bones) if i not in chosen], "simple": [{"a": index[b], "b": b, **ident} for b in ordered], "chain": [], "extracted": ident}]
    out = {"status": "SOURCE_GEOMETRY_FITTED_NOT_GAMEPLAY_CERTIFIED", "source_sha256": "",
           "ragdoll_skeleton": {"name": rag_bones[0]["name"], "bones": rag_bones}, "bodies": bodies, "mappers": mappers,
           "limitations": ["Capsules fitted to skin weights; RoR2 hurtbox shapes are not used directly"]}
    Path(out_path).write_text(json.dumps(out, indent=1))
    return len(bodies)


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("src"); ap.add_argument("out")
    ap.add_argument("--min-share", type=float, default=0.012)
    ap.add_argument("--max-bodies", type=int, default=MAX_BODIES)
    ap.add_argument("--low-band", type=float, default=0.0)
    ap.add_argument("--low-max", type=int, default=0)
    a = ap.parse_args()
    print(build(a.src, a.out, a.min_share, a.max_bodies, a.low_band, a.low_max), "bodies")
