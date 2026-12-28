"""Extract Granny (DVloper's Granny, Unity 6000.0.58f2) into the source format the native builder consumes.

    tools/.venv/Scripts/python.exe tools/granny/gr_extract.py

Inputs: the owner's Steam install (read only), level3: GrannyParent (NavMeshAgent + EnemyAIGranny) -> GrannyTest6 (legacy
Animation + AudioSource) -> "Granny" (SkinnedMeshRenderer) and the rigid parts on her bones (eyes, hair, teeth, eyelids,
the bloody bat). The Halloween / Christmas props are skipped. Writes extracted/granny/granny/ (never committed), the same
files as tools/valheim/vh_extract.py: skeleton.json model.json textures/*.dds clips/<id>.json + manifest.json clips.json
gameplay.json.
Space: Unity (left handed, metres, Y up) relative to GrannyParent (the NavMeshAgent body, feet at its origin), turned
180 deg about Y so she faces -Z. Clips: the legacy AnimationClips are plain Hermite key curves (rotation / position /
scale per bone path under GrannyTest6), evaluated here at 30 fps - no reference lab needed.
"""
import json
import math
from pathlib import Path
import sys

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "ror2"))
import gr_unity as g  # noqa: E402
import ror2_unity as u  # noqa: E402
from ror2_extract import R180, unit_columns, texture_image, material_info, write_dds, tex_name  # noqa: E402
from hk_spline_encode import encode_clip  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "extracted/granny/granny"
DST = "c6610"
FPS = 30
SKIP_PROPS = ("HALLOWEEN", "CHRISTMAS", "Witch_", "SantaMask")
RIGID = ("Eyes", "Hair", "Tand", "EyesLock", "BatBloody")


def find_host(env):
    scripts = g.script_index(env)
    by = {(o.assets_file.name, o.path_id): o for o in env.objects}
    for o in env.objects:
        if o.type.name == "MonoBehaviour":
            s = g.script_of(o, scripts)
            if s and s[0] == "EnemyAIGranny":
                tree = g.read_script(o, s)
                return by[(o.assets_file.name, tree["m_GameObject"]["m_PathID"])].read(), tree
    raise RuntimeError("EnemyAIGranny not found")


def child(go, name):
    for c in go.m_Transform.read().m_Children:
        cg = c.read().m_GameObject.read()
        if cg.m_Name == name:
            return cg
    raise KeyError(name)


def hermite(keys, t):
    """Unity AnimationCurve: cubic Hermite between keys with their slopes (constant outside)."""
    if t <= keys[0].time:
        return keys[0].value
    if t >= keys[-1].time:
        return keys[-1].value
    for a, b in zip(keys, keys[1:]):
        if t <= b.time:
            dt = b.time - a.time
            if dt <= 0:
                return b.value
            s = (t - a.time) / dt
            m0, m1 = a.outSlope * dt, b.inSlope * dt
            if not (math.isfinite(m0) and math.isfinite(m1)):  # stepped keys
                return a.value
            s2, s3 = s * s, s * s * s
            return (2 * s3 - 3 * s2 + 1) * a.value + (s3 - 2 * s2 + s) * m0 + (-2 * s3 + 3 * s2) * b.value + (s3 - s2) * m1
    return keys[-1].value


def _nlerp(a, b, w):
    a, b = np.asarray(a, float), np.asarray(b, float)
    if np.dot(a, b) < 0:
        b = -b
    q = a * (1 - w) + b * w
    return q / max(1e-9, np.linalg.norm(q))


def vec(v, n):
    return [getattr(v, c) for c in "xyzw"[:n]]


def curve3(c, t, n):
    keys = c.curve.m_Curve
    if not keys:
        return None
    comps = list(zip(*[(vec(k.value, n), vec(k.inSlope, n), vec(k.outSlope, n), k.time) for k in keys]))
    out = []
    for i in range(n):
        class K:  # one component's keys
            pass
        ks = []
        for vals, ins, outs, time in zip(comps[0], comps[1], comps[2], comps[3]):
            k = K()
            k.time, k.value, k.inSlope, k.outSlope = time, vals[i], ins[i], outs[i]
            ks.append(k)
        out.append(hermite(ks, t))
    return out


def extract(sole=0.0):
    """sole: the lowest vertex height of a previous pass (her soles sit above the toe bones): taken off the lift."""
    env = g.load("level3", "sharedassets3.assets")
    parent, ai = find_host(env)
    root = child(parent, "GrannyTest6")  # the Animation root: clip paths are relative to it
    anim = u.component(root, "Animation")
    (OUT / "textures").mkdir(parents=True, exist_ok=True)
    (OUT / "clips").mkdir(parents=True, exist_ok=True)
    for old in (OUT / "clips").glob("*.json"):
        old.unlink()

    # ---- rig: every transform under GrannyTest6 except the seasonal props
    bones, parents, paths, rest = [], [], [], []

    def walk(t, parent_index, path):
        go = t.m_GameObject.read()
        if any(s in go.m_Name for s in SKIP_PROPS):
            return
        idx = len(bones)
        bones.append(go)
        parents.append(parent_index)
        paths.append(path)
        rest.append(u.local_trs(t))
        for c in t.m_Children:
            ct = c.read()
            cg = ct.m_GameObject.read()
            walk(ct, idx, f"{path}/{cg.m_Name}" if path else cg.m_Name)
    walk(root.m_Transform.read(), -1, "")
    # bone 0 is GrannyTest6 itself (its local transform relative to GrannyParent); R180 and the world scale (Granny's
    # player is 2.45 units tall -> 1.8 m) give Nightreign model space; the feet are grounded once the pose is known
    rules = json.loads((ROOT / "tools/granny/granny_rules.json").read_text())
    k = float(rules["world_scale"])
    mdl = R180 @ np.diag([k, k, k, 1.0])

    def worlds(local):
        out = []
        for i, l in enumerate(local):
            m = u.trs(*l)
            out.append(mdl @ m if parents[i] < 0 else out[parents[i]] @ m)
        return out

    def nr_locals(ws):
        norm = []
        for w in ws:
            n = w.copy()
            n[:3, :3] = unit_columns(w[:3, :3])
            norm.append(n)
        out = [((0.0, 0.0, 0.0), (0.0, 0.0, 0.0, 1.0), (1.0, 1.0, 1.0))]
        for i in range(len(ws)):
            par = np.eye(4) if parents[i] < 0 else norm[parents[i]]
            t, q, s = u.decompose(np.linalg.inv(par) @ norm[i])
            out.append((tuple(map(float, t)), tuple(map(float, q)), tuple(map(float, s))))
        return out, norm

    # the scene pose is tiny (GrannyTest6 x0.02): every legacy clip carries scale curves on all bones that bring her to
    # size, so the rig and skin take the pose she is seen in - idle at t = 0
    anim_ = anim.read()
    clips = {c.read().m_Name: c.read() for c in anim_.m_Animations if c.m_PathID}
    if anim_.m_Animation.m_PathID:  # two clips are named "idle": the component's default one is what she plays
        default = anim_.m_Animation.read()
        clips[default.m_Name] = default
    path_index = {p_: i for i, p_ in enumerate(paths)}

    def sample(clip, t):
        local = list(rest)
        for kind, n in (("m_RotationCurves", 4), ("m_PositionCurves", 3), ("m_ScaleCurves", 3)):
            for c in getattr(clip, kind):
                i = path_index.get(c.path)
                if i is None:
                    continue
                v = curve3(c, t, n)
                if v is None:
                    continue
                tt, q, sc = local[i]
                if n == 4:
                    q = tuple(np.asarray(v) / max(1e-9, np.linalg.norm(v)))
                elif kind == "m_PositionCurves":
                    tt = tuple(v)
                else:
                    sc = tuple(v)
                local[i] = (tt, q, sc)
        return local
    rest = sample(clips["idle"], 0.0)
    rest_w = worlds(rest)
    # feet on the ground: the lowest bone of the idle pose (toe tips) at y 0
    lift = -min(float(w[1, 3]) for w in rest_w) - sole
    mdl = np.eye(4)
    mdl[1, 3] = lift
    mdl = mdl @ R180 @ np.diag([k, k, k, 1.0])
    rest_w = worlds(rest)
    rest_nr, rest_norm = nr_locals(rest_w)
    seen, names = {}, ["Master"]
    for b in bones:
        k = seen.get(b.m_Name, 0)
        seen[b.m_Name] = k + 1
        names.append(b.m_Name if k == 0 else f"{b.m_Name}_{k}")
    nr_parent = [-1] + [0 if p < 0 else p + 1 for p in parents]
    (OUT / "skeleton.json").write_text(json.dumps({"bones": [
        {"name": names[i], "path": "Master" if i == 0 else paths[i - 1] or names[i], "lock_translation": False, "parent": nr_parent[i],
         "t": [*rest_nr[i][0], 0.0], "r": list(rest_nr[i][1]), "s": [*rest_nr[i][2], 0.0]} for i in range(len(names))],
        "model_scale": 1.0, "source": "Granny (Unity 6000.0.58f2) GrannyTest6"}, indent=1))
    nodes = [{"name": names[i], "parent": nr_parent[i], "t": list(rest_nr[i][0]), "q": list(rest_nr[i][1]), "s": list(rest_nr[i][2])}
             for i in range(len(names))]
    index_of = {b.object_reader.path_id: i + 1 for i, b in enumerate(bones)}

    # ---- meshes
    from UnityPy.helpers.MeshHelper import MeshHandler
    meshes, materials, textures = [], [], {}

    def material_entry(mat):
        name, tex, floats, colors = material_info(mat)
        entry = {"name": tex_name(f"granny_{name}"), "albedo": None, "normal": None, "emissive": None, "cull": floats.get("_Cull", 2),
                 "alpha_cutoff": None}
        for slot, role in (("_MainTex", "albedo"), ("_BumpMap", "normal")):
            ptr = tex.get(slot)
            if not ptr or not ptr.get("m_PathID"):
                continue
            reader = mat.assets_file.objects.get(ptr["m_PathID"]) if ptr["m_FileID"] == 0 else None
            if reader is None and ptr["m_FileID"]:
                ext = mat.assets_file.externals[ptr["m_FileID"] - 1].path.rsplit("/", 1)[-1]
                f = next((x for n_, x in env.files.items() if n_.endswith(ext)), None)
                reader = f.objects.get(ptr["m_PathID"]) if f else None
            if reader is None:
                continue
            tname = tex_name(f"{DST}_{reader.peek_name()}")
            if tname not in textures:
                img = texture_image(reader, normal=(role == "normal"))
                # write_dds halves each mip from the 4-aligned top: odd sizes (Granny's eyelid map) need power-of-two edges
                p2 = tuple(1 << max(2, (d - 1).bit_length()) for d in img.size)
                if p2 != img.size:
                    from PIL import Image
                    img = img.resize(p2, Image.LANCZOS)
                textures[tname] = write_dds(img, OUT / "textures" / f"{tname}.dds", "n" if role == "normal" else "a")
            entry[role] = tname
        if entry["name"] == "granny_Eye" and entry["albedo"]:
            from PIL import Image
            white = Image.new("RGBA", (64, 64), (255, 255, 255, 255))
            for role in ("albedo", "emissive"):
                tname = f"{DST}_eye_white_{role}"
                textures[tname] = write_dds(white, OUT / "textures" / f"{tname}.dds", "a")
                entry[role] = tname
        return entry if entry["albedo"] else None

    def add(label, h, per_vertex, bi, bw, mats):
        verts = np.c_[np.array(h.m_Vertices), np.ones(len(h.m_Vertices))]
        pos = np.einsum("nab,nb->na", per_vertex, verts)[:, :3]
        lin = per_vertex[:, :3, :3]
        inv_t = np.transpose(np.linalg.inv(lin + np.eye(3) * 1e-12), (0, 2, 1))
        nrm = np.einsum("nab,nb->na", inv_t, np.array(h.m_Normals, dtype=float)) if h.m_Normals else np.tile([0, 1, 0], (len(pos), 1))
        nrm /= np.maximum(np.linalg.norm(nrm, axis=1, keepdims=True), 1e-9)
        tan = np.array(h.m_Tangents, dtype=float) if h.m_Tangents else np.tile([1, 0, 0, 1], (len(pos), 1)).astype(float)
        tdir = np.einsum("nab,nb->na", lin, tan[:, :3])
        tdir /= np.maximum(np.linalg.norm(tdir, axis=1, keepdims=True), 1e-9)
        tan = np.c_[tdir, np.where(tan[:, 3] < 0, -1.0, 1.0)]
        uv = [(c_[0], 1.0 - c_[1]) for c_ in (h.m_UV0 or [(0, 0)] * len(pos))]
        for s_, faces in enumerate(h.get_triangles()):
            mat = mats[s_] if s_ < len(mats) else (mats[-1] if mats else None)
            entry = material_entry(mat) if mat is not None else None
            if entry is None:
                continue
            if entry not in materials:
                materials.append(entry)
            used = sorted({v for f in faces for v in f})
            remap = {v: i for i, v in enumerate(used)}
            meshes.append({"material": materials.index(entry), "renderer": label, "positions": pos[used].round(6).tolist(),
                           "normals": nrm[used].round(5).tolist(), "tangents": tan[used].round(5).tolist(), "uvs": [uv[v] for v in used],
                           "bone_indices": [bi[v] for v in used], "bone_weights": [bw[v] for v in used],
                           "triangles": [[remap[a], remap[b], remap[c]] for a, b, c in faces]})
        print(f"mesh {label}: {len(pos)} vertices", flush=True)

    def mats_of(renderer):
        return [m.deref() if m.m_PathID else None for m in renderer.m_Materials]

    for i, b in enumerate(bones):
        smr = u.component(b, "SkinnedMeshRenderer")
        if smr is not None:
            r = smr.read()
            mesh = r.m_Mesh.read()
            h = MeshHandler(mesh)
            h.process()
            bindposes = [u.unity_matrix(bp) for bp in mesh.m_BindPose]
            bone_index = [index_of.get(t.read().m_GameObject.path_id, 0) for t in r.m_Bones]
            skin_m = np.array([rest_w[bone_index[k] - 1] @ bp if bone_index[k] > 0 else mdl @ bp for k, bp in enumerate(bindposes)])
            n = len(h.m_Vertices)
            idx = np.array([(list(ix) + [0, 0, 0, 0])[:4] for ix in (h.m_BoneIndices or [(0, 0, 0, 0)] * n)])
            wts = np.array([(list(ws) + [0, 0, 0, 0])[:4] for ws in (h.m_BoneWeights or [(1, 0, 0, 0)] * n)], dtype=float)
            wts /= np.maximum(wts.sum(1, keepdims=True), 1e-9)
            per_vertex = np.einsum("nj,njab->nab", wts, skin_m[idx])
            bi = [[bone_index[k] if w > 0 else 0 for k, w in zip(ix, ws)] for ix, ws in zip(idx.tolist(), wts.tolist())]
            add(b.m_Name, h, per_vertex, bi, wts.round(5).tolist(), mats_of(r))
        elif b.m_Name in RIGID:
            mf, mr = u.component(b, "MeshFilter"), u.component(b, "MeshRenderer")
            if mf is None or mr is None:
                continue
            mesh = mf.read().m_Mesh.read()
            h = MeshHandler(mesh)
            h.process()
            n = len(h.m_Vertices)
            per_vertex = np.repeat(rest_w[i][None, :, :], n, axis=0)
            add(b.m_Name, h, per_vertex, [[i + 1, 0, 0, 0]] * n, [[1.0, 0.0, 0.0, 0.0]] * n, mats_of(mr.read()))

    def point(name):
        i = names.index(name)
        return i, [round(float(c), 4) for c in rest_norm[i - 1][:3, 3]]
    dummies, dummy_names = [], {}
    for did, label, cands in ((100, "Head", ["Head", "head", "Bip01 Head"]), (101, "Chest", ["Spine2", "Spine1", "Bip01 Spine2", "Bip01 Spine1", "Spine"]),
                              (102, "RightHand", ["RightHand", "Bip01 R Hand", "R_Hand"]), (103, "LeftHand", ["LeftHand", "Bip01 L Hand", "L_Hand"]),
                              (104, "Eye", ["GrannyEyes"])):
        hit = next((c for c in cands if c in names), None)
        if hit is None:
            hit = next((n for n in names if any(c.lower() in n.lower() for c in cands)), None)
        if hit is None:
            print(f"WARNING: no bone for dummy {label} ({cands})")
            continue
        i, pnt = point(hit)
        dummies.append({"id": did, "name": label, "bone": i, "position": pnt, "forward": [0.0, 0.0, -1.0], "up": [0.0, 1.0, 0.0]})
        dummy_names[label] = did
    height = max(max(p[1] for p in m["positions"]) for m in meshes)
    low = min(min(p[1] for p in m["positions"]) for m in meshes)
    model = {"dst": DST, "nodes": nodes, "meshes": meshes, "materials": materials, "textures": textures, "dummies": dummies,
             "dummy_names": dummy_names, "model_scale": 1.0, "nr_scale": 1.0, "body_fx": [], "model_prefab": "GrannyParent",
             "height_m": round(float(height), 3)}
    (OUT / "model.json").write_text(json.dumps(model))
    print(f"bones {len(names)}, meshes {len(meshes)}, height {height:.3f} m, lowest vertex {low:.3f} m, bones: {names[:12]}")

    # ---- clips
    manifest, meta = [], {}

    def length_of(clip):
        ends = [c.curve.m_Curve[-1].time for k in ("m_RotationCurves", "m_PositionCurves", "m_ScaleCurves") for c in getattr(clip, k) if c.curve.m_Curve]
        return max(ends) if ends else 0.0

    def emit(aid, name, clip, speed, loop, travel=0.0, master=None, length=None):
        src_len = length_of(clip)
        length = length if length is not None else (src_len / speed if speed > 0 else src_len)
        n = max(2, int(round(length * FPS)) + 1)
        frames = []
        for f in range(n):
            t = min(src_len, (f / (n - 1)) * length * speed)
            ws = worlds(sample(clip, t))
            if master is not None:
                m = master(f, n)
                ws = [m @ w for w in ws]
            frames.append(nr_locals(ws)[0])
        if loop and len(frames) > 8:
            seam = max(1 - abs(float(np.dot(a[1], b[1]))) for a, b in zip(frames[0], frames[-1]))
            if seam > 1e-3:
                k = max(2, min(len(frames) // 4, int(.4 * FPS)))
                for j in range(k):
                    w = (j + 1) / k
                    w = w * w * (3 - 2 * w)
                    fi = len(frames) - k + j
                    frames[fi] = [(tuple(np.add(np.multiply(a[0], 1 - w), np.multiply(b[0], w))),
                                   tuple(_nlerp(a[1], b[1], w)), tuple(np.add(np.multiply(a[2], 1 - w), np.multiply(b[2], w))))
                                  for a, b in zip(frames[fi], frames[0])]
                print(f"  {name}: loop seam {seam:.4f} closed over the last {k} frames")
        enc = encode_clip(frames, FPS, aid, DST)
        enc["source_entry"] = name
        (OUT / "clips" / f"{aid}.json").write_text(json.dumps(enc))
        manifest.append({"anim_id": aid, "duration": enc["duration"], "source_entry": name, "status": "ok"})
        meta[str(aid)] = {"name": name, "duration": enc["duration"], "loop": loop, "travel_mps": round(travel, 4), "travel_dir": [0.0, -1.0],
                          "events": [], "source": clip.m_Name, "speed": speed}
        print(f"clip {aid} {name}: {clip.m_Name} x{speed} -> {enc['duration']:.3f} s{' loop' if loop else ''}{f' {travel} m/s' if travel else ''}", flush=True)

    sp = rules["speeds"]
    emit(3000, "Idle", clips["idle"], 1.0, True)
    emit(3001, "Loco Patrol", clips["Walk"], sp["patrol_anim"], True, sp["patrol_mps"])
    emit(3002, "Loco Chase", clips["Walk"], sp["chase_anim"], True, sp["chase_mps"])
    emit(3003, "Hit", clips["Hit"], 1.0, False)
    # the swing's strike: the frame where the bat moves fastest (Granny's catch is a distance check, attackDistance 3.5
    # units; the clip carries no event)
    bat = paths.index(next(p_ for p_ in paths if p_.endswith("BatBloody")))
    hit_len = length_of(clips["Hit"])
    ts = [i / FPS for i in range(int(hit_len * FPS) + 1)]
    pos = [worlds(sample(clips["Hit"], t))[bat][:3, 3] for t in ts]
    speed = [float(np.linalg.norm(b - a)) * FPS for a, b in zip(pos, pos[1:])]
    hit_time = round(ts[int(np.argmax(speed))], 3)
    meta["3003"]["events"] = [{"time": hit_time, "function": "Strike", "string": "", "float": round(max(speed), 3)}]
    print(f"Hit strike at {hit_time} s (bat {max(speed):.2f} m/s)")
    emit(3004, "Look", clips["Look"], 1.0, True)

    def fall(f, n):  # Granny is knocked out by a shot in her game (ragdoll); the native death role gets a fall
        k = min(1.0, (f / max(1, n - 1)) ** 1.6)
        a = math.radians(90 * k)
        m = np.eye(4)
        m[:3, :3] = [[math.cos(a), -math.sin(a), 0], [math.sin(a), math.cos(a), 0], [0, 0, 1]]
        return m
    emit(3005, "Death", clips["idle"], 0.0, False, master=fall, length=1.2)  # the first idle frame held, falling over 1.2 s
    (OUT / "clips" / "manifest.json").write_text(json.dumps({"clips": manifest}, indent=1))
    (OUT / "clips.json").write_text(json.dumps(meta, indent=1))
    agent = u.component(parent, "NavMeshAgent")
    a = agent.read_typetree() if agent else {}
    gameplay = {"capsule": {"radius": float(a.get("m_Radius", .4)), "height": float(a.get("m_Height", 2.0))},
                "agent": {k: a.get(k) for k in ("m_Speed", "m_AngularSpeed", "m_Acceleration", "m_StoppingDistance", "m_BaseOffset", "m_Radius", "m_Height")},
                "hit_time": hit_time,
                "ai": {k: ai.get(k) for k in ("attackDistance", "speed", "offScreenDot", "blindTimer", "walkSpeed", "walkAnimSpeed")}}
    (OUT / "gameplay.json").write_text(json.dumps(gameplay, indent=1, default=str))
    print(f"granny: {len(names)} bones, {len(meshes)} meshes, {len(meta)} clips -> {OUT}")
    return low


if __name__ == "__main__":
    low = extract()
    if abs(low) > .005:  # second pass with the soles on the ground
        extract(low)
