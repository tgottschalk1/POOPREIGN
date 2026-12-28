"""Lords of the Fallen character (tools/lotf/LotfExport raw files) -> the shared intermediate of the imports
(model.json, skeleton.json, textures/*.dds, clips/<id>.json, clips.json) in extracted/lotf/<key>/.

    tools/.venv/Scripts/python.exe tools/lotf/lotf_extract.py bellman

Space: Unreal is left handed, Z up, cm; these characters face +X. Nightreign models are left handed, Y up, face -Z.
So the change of space is a proper rotation, p' = (-y, z, -x) / 100: quaternions rotate their vector part, no mirroring.
Clips: 60 fps -> 30 fps; the root bone's horizontal travel and yaw become root motion, its height stays in the pose.
"""
import json, math, re, shutil, sys
from pathlib import Path
import numpy as np
from PIL import Image
HERE = Path(__file__).resolve().parent; ROOT = HERE.parents[1]
for d in ("tools/ror2", "tools/mhw"): sys.path.insert(0, str(ROOT / d))
sys.path.insert(0, str(HERE))
OUT = ROOT / "extracted/lotf"; FPS = 30.0
P = np.array([[0., -1, 0], [0, 0, 1], [-1, 0, 0]])

def roster(): return json.loads((ROOT / "data/lotf_roster.json").read_text())["units"]
def cv(t): return np.asarray(t) @ P.T * 0.01
def cq(q): q = np.asarray(q, float); return np.concatenate([q[..., :3] @ P.T, q[..., 3:]], -1)
def cs(s): return np.asarray(s) @ np.abs(P).T
def qmul(a, b):
    a, b = np.broadcast_arrays(a, b); x, y, z, w = np.moveaxis(a, -1, 0); X, Y, Z, W = np.moveaxis(b, -1, 0)
    return np.stack([w*X + x*W + y*Z - z*Y, w*Y - x*Z + y*W + z*X, w*Z + x*Y - y*X + z*W, w*W - x*X - y*Y - z*Z], -1)
def qrot(q, v):
    u, w = q[..., :3], q[..., 3:]; t = 2 * np.cross(u, v); return v + w * t + np.cross(u, t)
def world(parents, t, q, s):
    """local TRS arrays (..., bones, 3|4) -> world positions / rotations / scales (parents come first)"""
    wt, wq, ws = np.array(t, float), np.array(q, float), np.array(s, float)
    for i, p in enumerate(parents):
        if p >= 0:
            wt[..., i, :] = wt[..., p, :] + qrot(wq[..., p, :], ws[..., p, :] * t[..., i, :]); wq[..., i, :] = qmul(wq[..., p, :], q[..., i, :]); ws[..., i, :] = ws[..., p, :] * s[..., i, :]
    return wt, wq, ws

def load_mesh(raw, stem):
    m = json.loads((raw / f"{stem}.json").read_text()); f = raw / f"{stem}.bin"
    v = np.fromfile(f, "<f4", m["vertices"] * 20).reshape(-1, 20); i = np.fromfile(f, "<u4", m["indices"], offset=m["vertices"] * 80).reshape(-1, 3)
    return m, v, i

def pick(mat, *ends):
    """the material's own map by name ending: the texture whose name shares most with the material's, never a shared detail map"""
    c = [n for n in dict.fromkeys(mat["textures"].values()) if n.upper().endswith(ends) and n.startswith("T_") and not n.startswith(("T_Fabric", "T_Metal", "T_LowerCity", "T_BurnedWall", "T_BasicNoise", "T_MonsterSoldier"))]
    return c[0] if c else None

def start_offset(raw, a, c, root):
    """how far (cm, on the ground) the clip's first frame stands off its origin"""
    if root not in a["bones"]: return 0.0
    f = min(a["frames"] - 1, int(round(c["segs"][0][0] * a["fps"]))) if c.get("segs") else 0
    d = np.fromfile(raw / "anim" / f"{c['anim']}.bin", "<f4").reshape(a["frames"], len(a["bones"]), 10); return float(np.abs(d[f, a["bones"].index(root), :2]).max())

FORM = 2   # raise it when one_clip changes: every clip is made again

def fit_bones(names, parents, meshes, budget=250):
    """Nightreign reads bone indices as 8 bits: a skinned bone above 255 moves with bone index & 255 (the Marauder's axe hung in the air, Pieta's legs followed her arm).
    Returns the new order of the bones (skinned ones and their ancestors first) and the skinned bones folded into an ancestor (the ones with the least skin); order None = all fits already."""
    w = np.zeros(len(names) + 1)
    for me in meshes: np.add.at(w, np.array(me["bone_indices"]).ravel(), np.array(me["bone_weights"], float).ravel())
    w = w[1:]; used = {int(i) for i in np.nonzero(w > 0)[0]}
    if max(used) + 1 <= budget: return None, {}
    def closure(keep):
        c = set()
        for i in keep:
            while i >= 0 and i not in c: c.add(i); i = parents[i]
        return c
    keep, w = set(used), w.copy(); front = closure(keep); fold = {}
    while len(front) > budget:
        up = {parents[i] for i in front}; i = min((i for i in keep if i not in up), key=lambda i: w[i]); keep.remove(i); j = parents[i]
        while j >= 0 and j not in keep and not any(j == parents[x] for x in front if x != i): j = parents[j]   # an ancestor that stays
        keep.add(j); w[j] += w[i]; fold[i] = j; front = closure(keep)
    for i in fold:
        while fold[i] in fold: fold[i] = fold[fold[i]]
    return sorted(front) + [i for i in range(len(names)) if i not in front], fold

def one_clip(job):
    """one animation -> clips/<id>.json (runs in a worker process); returns its clips.json entry"""
    from hk_spline_encode import encode_clip
    raw, out, dst, name, c, a, names, parents, bt, bq, bs, scale, rig, order = job
    nb = len(a["bones"]); d = np.fromfile(raw / "anim" / f"{c['anim']}.bin", "<f4").reshape(a["frames"], nb, 10)
    segs = c.get("segs"); length = sum(x[2] for x in segs) if segs else a["length"]   # montage pieces [animation start, rate, seconds]: the game retimes one swing
    n = max(2, int(round(length * FPS)) + 1); at_ = np.linspace(0, a["frames"] - 1, n)
    if segs:
        tm = np.linspace(0, length, n); ends = np.cumsum([x[2] for x in segs]); k = np.minimum(np.searchsorted(ends, tm, "left"), len(segs) - 1)
        at_ = np.array([(segs[j][0] + (t - (ends[j] - segs[j][2])) * segs[j][1]) * a["fps"] for j, t in zip(k, tm)])
    d = d[np.clip(np.round(at_).astype(int), 0, a["frames"] - 1)]
    at = {b: i for i, b in enumerate(a["bones"])}; T, Q, S = (np.repeat(x[None], n, 0).copy() for x in (bt, bq, bs))
    for i, b in enumerate(names):
        if b in at: T[:, i], Q[:, i], S[:, i] = cv(d[:, at[b], :3]) * scale, cq(d[:, at[b], 3:7]), cs(d[:, at[b], 7:10])
    y0 = 2 * math.atan2(Q[0, 0, 1], Q[0, 0, 3]); y0 = (y0 + math.pi) % (2 * math.pi) - math.pi
    if c.get("loop") and abs(y0) > 0.9:   # a walk made for a body turned aside (Shuja Warrior: 90 degrees): it would move sideways for ever
        print(f"  clip {c['id']} {name}: starts turned by {math.degrees(y0):.0f} degrees, turned back"); u = np.array([0., math.sin(-y0 / 2), 0., math.cos(y0 / 2)])
        Q[:, 0] = qmul(np.repeat(u[None], n, 0), Q[:, 0]); x, z = T[:, 0, 0].copy(), T[:, 0, 2].copy(); T[:, 0, 0], T[:, 0, 2] = x * math.cos(-y0) + z * math.sin(-y0), -x * math.sin(-y0) + z * math.cos(-y0)
    # yaw of the root relative to its first frame, about +Y; travel relative to the first frame
    rel = qmul(Q[:, 0], Q[0, 0] * [-1, -1, -1, 1]); yaw = np.unwrap(2 * np.arctan2(rel[:, 1], rel[:, 3])); travel = T[:, 0] - T[0, 0]
    und = np.stack([0 * yaw, np.sin(-yaw / 2), 0 * yaw, np.cos(yaw / 2)], -1); Q[:, 0] = qmul(und, Q[:, 0]); T[:, 0, 0] = T[:, 0, 2] = 0.   # some clips start metres off their origin; the game only uses the difference
    T[:, 0, 1] += c.get("lift", 0.0)
    # a body that wanders off its own root would jump back when the clip ends: there the root follows the body
    hip = next((names.index(b) for b in ("spine_pelvis_jnt", "spine_a_jnt") if b in names), None); follows = 0.
    if hip is not None and not c.get("loop"):
        chain, i = [], hip
        while i >= 0: chain.insert(0, i); i = parents[i]
        at0 = {b: k for k, b in enumerate(chain)}; from cloth import world as pose; D = pose([at0.get(parents[b], -1) for b in chain], T[:, chain], Q[:, chain], S[:, chain])[0][:, -1][:, [0, 2]]; D = D - D[0]
        if np.linalg.norm(D[-1]) > 0.3:
            w = np.exp(-(np.arange(-9, 10) / 4.0) ** 2); w /= w.sum(); D = np.stack([np.convolve(np.pad(D[:, k], 9, "edge"), w, "valid") for k in (0, 1)], 1); D = D - D[0]; follows = float(np.linalg.norm(D[-1]))
            T[:, 0, 0] -= D[:, 0]; T[:, 0, 2] -= D[:, 1]; cy, sy = np.cos(yaw), np.sin(yaw); travel[:, 0] += D[:, 0] * cy + D[:, 1] * sy; travel[:, 2] += -D[:, 0] * sy + D[:, 1] * cy
    loose = 0
    if rig is not None: import cloth; loose = cloth.bake(rig, T, Q, S, travel, yaw, bool(c.get("loop")), FPS)
    for f in range(1, n): Q[f] *= np.where((Q[f] * Q[f - 1]).sum(-1, keepdims=True) < 0, -1, 1)
    frames = [[((0., 0, 0), (0., 0, 0, 1), (1., 1, 1))] + [(tuple(map(float, T[f, i])), tuple(map(float, Q[f, i])), tuple(map(float, S[f, i]))) for i in (order or range(len(names)))] for f in range(n)]
    rm = [[float(x), 0., float(z), float(y)] for (x, _, z), y in zip(travel, yaw)]; dist = math.hypot(rm[-1][0], rm[-1][2]); moves = max(abs(r[0]) + abs(r[2]) + abs(r[3]) for r in rm) > 0.05
    enc = encode_clip(frames, FPS, int(c["id"]), dst, root_motion=rm if moves else None); enc["source_entry"] = a["path"]; (out / "clips" / f"{c['id']}.json").write_text(json.dumps(enc))
    loop = bool(c.get("loop")); entry = {"name": name, "duration": round(length, 4), "loop": loop, "travel_mps": round(dist / length, 3) if loop and moves else 0.0,
        "lift": c.get("lift", 0.0), "centred": True, "travel_dir": [round(rm[-1][0] / dist, 4), round(rm[-1][2] / dist, 4)] if dist > 1e-6 else [0., -1.], "yaw_deg": round(math.degrees(yaw[-1]), 1), "events": []}
    print(f"  clip {c['id']} {name}: {a['length']:.2f} s, travel {travel[-1].round(2)}, yaw {math.degrees(yaw[-1]):.0f}{f', {loose} loose points' if loose else ''}{f', root follows the body {follows:.2f} m' if follows else ''}")
    return str(c["id"]), entry

def extract(key):
    from mhw_extract import write_dds
    import cloth
    cfg = roster()[key]; dst = cfg["dst"]; raw = OUT / "raw" / key; out = OUT / key
    anims = json.loads((raw / "anims.json").read_text()); scale = cfg.get("scale", 1.0)   # below 1: arena giants
    # finished clips are kept when each one still has the same id, animation, loop flag and length (a retimed swing: sum of its pieces) and is newer than its source
    def kept():
        try: old = json.loads((out / "clips.json").read_text()); mf = json.loads((out / "clips/manifest.json").read_text()); man = {str(x["anim_id"]): x["source_entry"] for x in mf["clips"]}
        except (OSError, ValueError, KeyError): return False
        stamp = (out / "clips.json").stat().st_mtime
        if len(json.loads((out / "skeleton.json").read_text())["bones"]) > 250 and not mf.get("fit"): return False   # clips in the old bone order
        return mf.get("scale", 1.0) == scale and mf.get("form") == FORM and mf.get("cloth", 0) == (cloth.VERSION if key in cloth.DYNAMIC else 0) and len(old) == len(cfg["clips"]) and all((o := old.get(str(c["id"]))) and o["name"] == n and o["loop"] == bool(c.get("loop")) and man.get(str(c["id"])) == c["anim"]
            and abs(o["duration"] - (sum(x[2] for x in c["segs"]) if c.get("segs") else anims[c["anim"]]["length"])) < 2e-4 and (out / "clips" / f"{c['id']}.json").exists()
            and (raw / "anim" / f"{c['anim']}.bin").stat().st_mtime < stamp for n, c in cfg["clips"].items())
    keep = kept(); print(f"{key}: clips {'kept' if keep else 'converted'}")
    if out.exists(): shutil.rmtree(out / "textures" if keep else out, ignore_errors=False)   # only this tool writes here
    (out / "textures").mkdir(parents=True); (out / "clips").mkdir(exist_ok=True)
    m, v, ix = load_mesh(raw, "mesh"); src = m["bones"]; names = [b["name"] for b in src]
    bt, bq, bs = cv([b["t"] for b in src]) * scale, cq([b["r"] for b in src]), cs([b["s"] for b in src])
    parents = [b["parent"] for b in src]; wt, wq, ws = world(parents, bt, bq, bs)
    I = [0., 0, 0, 1]; r6 = lambda a: [round(float(x), 6) for x in a]
    bones = [dict(name="Master", path="Master", lock_translation=False, parent=-1, t=[0., 0, 0, 0], r=I, s=[1., 1, 1, 1])]
    for i, b in enumerate(src):
        p = bones[b["parent"] + 1]["path"] + "/" + b["name"]
        bones.append(dict(name=b["name"], path=p, lock_translation=False, parent=b["parent"] + 1, t=r6(bt[i]) + [0.], r=r6(bq[i]), s=r6(bs[i]) + [1.]))
    (out / "skeleton.json").write_text(json.dumps({"bones": bones, "model_scale": 1.0, "source": "Lords of the Fallen " + m["path"]}, indent=1))
    mats, tex, meshes = [], {}, []
    def material(mat):
        n = len(mats); stem = f"{dst}_{n:02d}"; img = lambda t: Image.open(raw / "tex" / f"{t}.png")
        d, nm, orm = pick(mat, "_D", "_BC", "_A", "_ALB", "_COL"), pick(mat, "_N", "_NRM"), pick(mat, "_ORM")
        own = lambda k: next((t for t in (mat["textures"].get(k),) if t and not t.startswith(("Base_", "T_Fabric", "T_Metal", "T_LowerCity", "T_BurnedWall")) and (raw / "tex" / f"{t}.png").exists()), None)
        d, nm, orm = d or own("BaseColor"), nm or own("Normal"), orm or own("ORM")   # creatures with other name endings: the material's own named slots
        print("  material", mat["name"], d, nm, orm)
        t = mat["textures"]
        if "RootColor" in mat["colors"] and t.get("Alpha"):   # hair / fur cards: diffuse (or plain) x root..tip colour, cut out by their own alpha map
            al = img(t["Alpha"]).convert("L"); f = np.asarray(img(t["Root"]).convert("L").resize(al.size))[..., None] / 255.
            col = np.array(mat["colors"]["RootColor"][:3]) * (1 - f) + np.array(mat["colors"]["TipColor"][:3]) * f
            base = t.get("Diffuse"); lin = (np.asarray(img(base).convert("RGB").resize(al.size)) / 255.) ** 2.2 if base and not base.startswith("Base_") else 1.0
            strand = 0.6 + 0.4 * np.asarray(img(t["Unique_Hair_Value"]).convert("L").resize(al.size))[..., None] / 255. if t.get("Unique_Hair_Value") else 1.0
            a = Image.fromarray(np.concatenate([np.clip(col * lin * strand, 0, 1) ** (1 / 2.2) * 255, np.asarray(al)[..., None].astype(float)], -1).astype("u1"), "RGBA"); d = nm = orm = None
        else: a = img(d).convert("RGBA") if d else Image.new("RGBA", (64, 64), (128, 128, 128, 255))
        bct = np.array((mat["colors"] or {}).get("Base Color Tint", [1, 1, 1])[:3], float)
        if d and bct.min() > 1.2: x = np.asarray(a).astype(float); x[..., :3] = np.clip((x[..., :3] / 255) ** 2.2 * bct, 0, 1) ** (1 / 2.2) * 255; a = Image.fromarray(x.astype("u1"), "RGBA"); print("  tint", bct.round(2))
        cut = mat["blend"] == "BLEND_Masked" and np.asarray(a)[..., 3].min() < 100
        if orm:  # Unreal lights occlusion separately; Nightreign's AMSN has no slot for it
            ao = np.asarray(img(orm).convert("RGB").resize(a.size))[..., :1] / 255.; x = np.asarray(a).astype(float); x[..., :3] *= 0.45 + 0.55 * ao; a = Image.fromarray(x.astype("u1"), "RGBA")
        tex[stem + "_a"] = write_dds(a if cut else a.convert("RGB"), out / "textures" / f"{stem}_a.dds", "a")
        tex[stem + "_n"] = write_dds((img(nm) if nm else Image.new("RGB", (64, 64), (128, 128, 255))).convert("RGB"), out / "textures" / f"{stem}_n.dds", "n")
        e = {}
        if orm: tex[stem + "_m"] = write_dds(img(orm).convert("RGB").split()[2], out / "textures" / f"{stem}_m.dds", "m"); e = {"metallic": stem + "_m"}
        glow = next((x for x in dict.fromkeys(t.values()) if x.startswith("T_") and re.search(r"_E(missive)?$", x) and "BurnedWall" not in x and (raw / "tex" / f"{x}.png").exists()), None)
        if glow:   # the material's own glow map x its tint (hue only: the engine's Glow shader blooms by itself)
            g = (np.asarray(img(glow).convert("RGB")) / 255.) ** 2.2; hue = np.array((mat["colors"] or {}).get("EmissiveTint", [1, 1, 1])[:3], float); g = g * (hue / hue.max() if hue.max() > 0 else 0.0)   # tint 0: switched off
            if (g.max(2) > 0.05).mean() > 0.0005: tex[stem + "_e"] = write_dds(Image.fromarray((np.clip(g, 0, 1) ** (1 / 2.2) * 255).astype("u1")), out / "textures" / f"{stem}_e.dds", "a"); print("  glow", glow, hue.round(2))
            else: glow = None
        mats.append({"name": f"{dst}_{mat['name']}", "albedo": stem + "_a", "normal": stem + "_n", "emissive": stem + "_e" if glow else None, "cull": 0 if cut or mat["two"] or any(k in mat["name"].lower() for k in ("cape", "skirt", "cloth", "hair")) else 2, "alpha_cutoff": 0.33 if cut else None, **e})
        return n
    def add(m, v, ix, rigid=None):
        pos, nor, tan = cv(v[:, :3]) * scale, v[:, 3:6] @ P.T, v[:, 6:9] @ P.T
        if rigid is not None:
            b, off = rigid; pos = qrot(wq[b], pos + off) + wt[b]; nor, tan = qrot(wq[b], nor), qrot(wq[b], tan)
        done = {}
        for s in m["sections"]:
            mat = m["materials"][s["MaterialIndex"]]
            if s["IsDisabled"] or not mat["name"] or "proxy" in mat["name"].lower() or "featherproxy" in (mat["slot"] or "").lower(): continue
            if cfg.get("drop") and re.search(cfg["drop"], mat["slot"] or "", re.I): continue
            if s["MaterialIndex"] not in done: done[s["MaterialIndex"]] = material(mat)
            f = ix[s["FirstIndex"] // 3:s["FirstIndex"] // 3 + s["NumFaces"]]; u, inv = np.unique(f, return_inverse=True); f = inv.reshape(-1, 3)
            bi, bw = v[u, 12:16].astype(int) + 1, v[u, 16:20].copy()
            if rigid is not None: bi[:] = rigid[0] + 1; bw[:] = (1, 0, 0, 0)
            bi[bw == 0] = 0; bw /= bw.sum(1, keepdims=True)
            c = np.cross(pos[u][f[:, 1]] - pos[u][f[:, 0]], pos[u][f[:, 2]] - pos[u][f[:, 0]]); out_ = (np.einsum("ij,ij->i", c, nor[u][f[:, 0]]) > 0).mean()
            if out_ < 0.5: f = f[:, ::-1]                      # the importers' order: cross(b-a, c-a) along the normal
            meshes.append({"material": done[s["MaterialIndex"]], "renderer": f"{mat['name']}_{len(meshes)}", "positions": pos[u].round(6).tolist(), "normals": nor[u].round(5).tolist(),
                           "tangents": np.c_[tan[u], np.where(v[u, 9] < 0, -1, 1)].round(5).tolist(), "uvs": v[u, 10:12].round(6).tolist(), "bone_indices": bi.tolist(), "bone_weights": bw.round(5).tolist(), "triangles": f.tolist()})
    add(m, v, ix)
    for k, w in enumerate(cfg.get("weapons", [])):
        add(*load_mesh(raw, f"mesh{k + 2}"), rigid=(names.index(w["bone"]), cv(w.get("offset", [0, 0, 0])) * scale))
    # capes: a grid of new bones behind the source's own, the skin below the shoulders moves over to them
    capes, axis = [], next((wt[names.index(b)][[0, 2]] for b in ("spine_c_jnt", "spine_pelvis_jnt") if b in names), np.zeros(2)); everything = np.concatenate([np.array(x["positions"]) for x in meshes]); loose = np.zeros(len(everything), bool); k = 0
    for me in meshes:
        N = len(me["positions"]); mat = mats[me["material"]]["name"]; k += N
        if re.search("cape|cloth|skirt|hair|robe", mat, re.I): loose[k - N:k] = True
        if key not in cloth.CAPES or not re.search(cloth.CAPES[key], mat): continue
        p_ = np.array(me["positions"])
        if np.ptp(p_[:, 1]) < 0.8: continue
        first = len(names); g = cloth.cape_grid(p_, np.array(me["bone_indices"]) - 1, np.array(me["bone_weights"]), wt, wq, first, axis); capes.append({"first": first, "bones": g[0], "grid": g[1], "src": g[2]})
        me["bone_indices"], me["bone_weights"] = (g[3] + 1).tolist(), g[4].round(5).tolist()
        for n_, up, at_ in g[0]:
            names.append(n_); parents.append(up); q_, s_ = np.array([0., 0, 0, 1]), np.ones(3); t_ = qrot(wq[up] * [-1, -1, -1, 1], at_ - wt[up]) / ws[up]; lq = wq[up] * [-1, -1, -1, 1]
            bt, bq, bs = np.vstack([bt, t_]), np.vstack([bq, lq]), np.vstack([bs, 1 / ws[up]]); wt, wq, ws = np.vstack([wt, at_]), np.vstack([wq, q_]), np.vstack([ws, s_])
            bones.append(dict(name=n_, path=bones[up + 1]["path"] + "/" + n_, lock_translation=False, parent=up + 1, t=r6(t_) + [0.], r=r6(lq), s=r6(bs[-1]) + [1.]))
        print(f"  cape {mat}: {len(g[0])} bones")
    order, fold = fit_bones(names, parents, meshes); place = {-1: 0}   # place: index in names -> index in bones
    for new, old in enumerate(order or range(len(names))): place[old] = new + 1
    if order:
        lut = np.array([0] + [place[fold.get(i, i)] for i in range(len(names))])
        for me in meshes: me["bone_indices"] = lut[np.array(me["bone_indices"])].tolist()
        bones = [bones[0]] + [{**bones[i + 1], "parent": place[parents[i]]} for i in order]; print(f"  bones: {len(names)}, reordered for 8-bit indices, {len(fold)} folded: {[names[i] for i in sorted(fold)]}")
    if capes or order: (out / "skeleton.json").write_text(json.dumps({"bones": bones, "model_scale": 1.0, "source": "Lords of the Fallen " + m["path"]}, indent=1))
    rig = cloth.Rig(names, parents, wt, wq, cloth.DYNAMIC.get(key), capes, cloth.capsules(names, wt, everything, None, loose)) if key in cloth.DYNAMIC else None
    if rig: print(f"  loose: {len(rig.dyn)} bones, {rig.count} points, capsules {[(names[a], round(r_, 2)) for a, _, r_ in rig.caps]}")
    # what the importer's winding is: measured on a finished import, so both agree
    allp = np.concatenate([np.array(x["positions"]) for x in meshes]); dummies, dn = [], {}
    for k, (n, b) in enumerate(cfg["dummies"].items()):
        j = names.index(b); dn[n] = 100 + k; dummies.append({"id": 100 + k, "name": n, "bone": place[j], "position": r6(wt[j]), "forward": [0., 0, -1], "up": [0., 1, 0]})
    (out / "model.json").write_text(json.dumps({"dst": dst, "nodes": [{"name": b["name"], "parent": b["parent"], "t": b["t"][:3], "q": b["r"], "s": b["s"][:3]} for b in bones], "meshes": meshes, "materials": mats, "textures": tex,
        "dummies": dummies, "dummy_names": dn, "model_scale": 1.0, "nr_scale": 1.0, "body_fx": [], "model_prefab": m["path"], "height_m": round(float(allp[:, 1].max()), 3)}))
    print(f"{key}: {len(bones)} bones, {len(meshes)} meshes, {len(allp)} vertices, bounds {allp.min(0).round(2)} {allp.max(0).round(2)}")
    if keep:   # clips from before the start offset / lift was handled: only those are encoded again
        old = json.loads((out / "clips.json").read_text())
        redo = {n: c for n, c in cfg["clips"].items() if old[str(c["id"])].get("lift", 0.0) != c.get("lift", 0.0) or not old[str(c["id"])].get("centred") and start_offset(raw, anims[c["anim"]], c, names[0]) * scale > 2}
        if redo: print(f"{key}: encoded again {sorted(redo)}")
        for n, c in redo.items(): i, e = one_clip((raw, out, dst, n, c, anims[c["anim"]], names, parents, bt, bq, bs, scale, rig, order)); old[i] = e
        if redo: (out / "clips.json").write_text(json.dumps(old, indent=1))
        return
    from concurrent.futures import ProcessPoolExecutor
    jobs = [(raw, out, dst, name, c, anims[c["anim"]], names, parents, bt, bq, bs, scale, rig, order) for name, c in cfg["clips"].items()]
    with ProcessPoolExecutor(4) as pool: clips = dict(pool.map(one_clip, jobs))
    (out / "clips.json").write_text(json.dumps(clips, indent=1))
    (out / "clips/manifest.json").write_text(json.dumps({"scale": scale, "form": FORM, "cloth": cloth.VERSION if rig else 0, "fit": 1, "clips": [{"anim_id": int(k), "duration": x["duration"], "source_entry": cfg["clips"][x["name"]]["anim"], "status": "ok"} for k, x in sorted(clips.items())]}, indent=1))

if __name__ == "__main__":
    for k in sys.argv[1:]: extract(k)
