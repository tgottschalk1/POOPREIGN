"""Hurtboxes from the monster's own hurt volumes (.col groups "damage_*") instead of capsules fitted to the skin.

MHW has 10-150 capsules per monster, several per bone; Nightreign takes ONE capsule per ragdoll bone. Capsules of a bone are
joined into the one that fits them best; bones over the limit (wing membranes) go to their nearest chosen ancestor / neighbour.
The ragdoll structure (bones, mappers, masses) is ror2_ragdoll's, fed with the chosen bones.

    tools/.venv/Scripts/python.exe tools/mhw/mhw_hurt.py <em> <work dir with model.json + skeleton.json> <out.json> [--measure old.json]
"""
import json
from pathlib import Path
import re
import sys

import numpy as np

sys.path[:0] = [str(Path(__file__).resolve().parent), str(Path(__file__).resolve().parents[1] / "ror2")]
import mhw_col  # noqa: E402
import mhw_mod3  # noqa: E402
import ror2_ragdoll as rag  # noqa: E402

# duplicates and states of other volumes: push volumes, "service" (generous copies), cracked bone armour, rage fins, traps
SKIP = re.compile(r"push|service|_skip|hibi|angry|ngry|trap|sound|_sp|omake|balloon", re.I)
MAX_BODIES = 40


def source_capsules(em):
    """[(node index, point a, point b, radius)] in the model's bind space (metres, Nightreign axes)."""
    skel = mhw_mod3.read(mhw_col.FILES / em / "00/mod" / f"{em}_00.mod3", lods=())[0]
    world = {}
    for b in skel:
        world[b.index] = b.local if b.parent < 0 else b.local @ world[b.parent]
    by_fn = {b.function: b.index for b in skel if b.function >= 0}
    out = []
    for g in mhw_col.read(em)["groups"].values():
        if not g["name"].lower().startswith(("damage", "damege")) or SKIP.search(g["name"]):
            continue
        for s in mhw_col.shapes(em, g["id"]):
            fa, fb = s["bones"]
            if fa not in by_fn or s["radius"] <= 0:
                continue
            fb = fb if fb in by_fn else fa
            pts = [(np.r_[np.array(o, float), 1.0] @ world[by_fn[f]])[:3] * [0.01, 0.01, -0.01]
                   for f, o in zip((fa, fb), s["offsets"])]
            out.append((by_fn[fa] + 1, *pts, s["radius"] / 100))
    return out


def cloud(caps, n=80, seed=1):
    """points filling the capsules evenly by volume, the same for the same input"""
    rng = np.random.default_rng(seed)
    out = []
    for _, a, b, r in caps:
        d = rng.normal(size=(n, 3))
        d *= (r * rng.random(n) ** (1 / 3) / np.linalg.norm(d, axis=1))[:, None]
        out.append(a + (b - a) * rng.random(n)[:, None] + d)
    return np.concatenate(out)


def inside(points, caps):
    hit = np.zeros(len(points), bool)
    for _, a, b, r in caps:
        d = b - a
        t = np.clip((points - a) @ d / max(1e-9, d @ d), 0, 1)
        hit |= np.linalg.norm(points - (a + t[:, None] * d), axis=1) <= r
    return hit


def join(caps):
    """one capsule for a bone's capsules: itself when single, else along their main axis"""
    if len(caps) == 1:
        return caps[0]
    pts = cloud(caps)
    c = pts.mean(0)
    _, _, vt = np.linalg.svd(pts - c, full_matrices=False)
    best = None
    for axis in vt:
        t = (pts - c) @ axis
        across = np.linalg.norm(pts - c - np.outer(t, axis), axis=1)
        for q in (80, 88, 95):
            r = float(np.percentile(across, q))
            lo, hi = np.percentile(t, 2) + r, np.percentile(t, 98) - r
            lo, hi = (lo, hi) if hi > lo else ((lo + hi) / 2,) * 2
            cand = (caps[0][0], c + axis * lo, c + axis * hi, r)
            score = coverage(caps, [cand])
            score = score[0] * score[1]
            if best is None or score > best[0]:
                best = (score, cand)
    return best[1]


def coverage(source, ours):
    """(share of the source volume ours covers, share of our volume that lies in the source)"""
    return float(inside(cloud(source), ours).mean()), float(inside(cloud(ours), source).mean())


def bodies_of(path, model):
    """capsules of a ragdoll source json in bind space"""
    j = json.loads(Path(path).read_text())
    bind = rag.worlds([{"t": n["t"], "r": n["q"], "s": n["s"], "parent": n["parent"]} for n in model["nodes"]])
    simple = {m["a"]: m["b"] for m in j["mappers"][1]["simple"]}
    out = []
    for b in j["bodies"]:
        w = bind[simple[b["bone"]]]
        out.append((simple[b["bone"]], *[(w @ np.r_[np.array(b[k][:3]), 1.0])[:3] for k in "ab"], b["radius"]))
    return out


def build(em, work, out_path):
    """number of bodies, or 0 when the monster has no hurt volumes in its collision file (the fitted capsules stay)"""
    work = Path(work)
    source = source_capsules(em)
    if not source:
        return 0
    model = json.loads((work / "model.json").read_text())
    nodes = model["nodes"]
    parents = [n["parent"] for n in nodes]
    groups = {}
    for c in source:
        groups.setdefault(c[0], []).append(c)
    size = lambda caps: sum(r * r * (np.linalg.norm(b - a) + r) for _, a, b, r in caps)

    def up(i):
        i = parents[i]
        while i > 0 and i not in groups:
            i = parents[i]
        return i if i > 0 else None
    while len(groups) > MAX_BODIES - 1:  # -1: ror2_ragdoll may add a common root
        for i in sorted(groups, key=lambda i: size(groups[i])):
            target = up(i)
            if target is None:
                centre = np.mean([c[1] for c in groups[i]], axis=0)
                target = min((k for k in groups if k != i), key=lambda k: np.linalg.norm(np.mean([c[1] for c in groups[k]], axis=0) - centre))
            groups[target] += groups.pop(i)
            break
    joined = {i: join(caps) for i, caps in groups.items()}
    # ror2_ragdoll picks bones by skin: hand it a model whose only skin is a dozen points on each chosen bone
    mesh = {"positions": [], "bone_indices": [], "bone_weights": []}
    for i, c in joined.items():
        for p in cloud([c], 16):
            mesh["positions"].append(p.tolist())
            mesh["bone_indices"].append([i])
            mesh["bone_weights"].append([1.0])
    tmp = work / "hurt_source"
    tmp.mkdir(exist_ok=True)
    (tmp / "model.json").write_text(json.dumps({"nodes": nodes, "meshes": [mesh]}))
    (tmp / "skeleton.json").write_text((work / "skeleton.json").read_text())
    rag.build(tmp, out_path, 0.0, MAX_BODIES)
    j = json.loads(Path(out_path).read_text())
    bind = rag.worlds([{"t": n["t"], "r": n["q"], "s": n["s"], "parent": n["parent"]} for n in nodes])
    simple = {m["a"]: m["b"] for m in j["mappers"][1]["simple"]}
    vols = []
    for b in j["bodies"]:
        node = simple[b["bone"]]
        if node in joined:
            _, p, q, r = joined[node]
            inv = np.linalg.inv(bind[node])
            b["a"], b["b"] = [(inv @ np.r_[x, 1.0])[:3].tolist() for x in (p, q)]
            b["radius"] = float(r)
            b["geometry_approximation"] = "MHW hurt volume (damage_* groups of its .col)"
        vols.append(b["radius"] ** 2 * (np.linalg.norm(np.array(b["a"]) - b["b"]) + 4 / 3 * b["radius"]))
    total = sum(b["mass"] for b in j["bodies"])
    for b, v in zip(j["bodies"], vols):
        b["mass"] = b["source_mass_override"] = round(max(1.0, total * v / sum(vols)), 3)
    j["limitations"] = ["One capsule per bone: a bone's MHW volumes are joined"]
    Path(out_path).write_text(json.dumps(j, indent=1))
    return len(j["bodies"])


if __name__ == "__main__":
    em, work, out = sys.argv[1:4]
    print(build(em, work, out), "bodies")
