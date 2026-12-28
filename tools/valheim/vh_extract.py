"""Extract one Valheim creature (data/valheim_roster.json) into the source format the native builder consumes.

    tools/.venv/Scripts/python.exe tools/valheim/vh_extract.py <key> [--lab]

Inputs: the prefab from the SoftRef bundles (UnityPy: skinned meshes, bind poses, materials, textures, Humanoid /
MonsterAI fields, weapon items, AnimatorController) and the reference lab's sampling of every clip (Unity's own
evaluation - Valheim creatures use Humanoid avatars, whose muscle clips only the engine can turn into bone poses;
--lab re-samples). Writes extracted/valheim/<key>/ (never committed), the same files as tools/ror2/ror2_extract.py:
  skeleton.json  model.json  textures/*.dds  clips/<id>.json + manifest.json  clips.json  gameplay.json
Space: Unity (left handed, metres, Y up) turned 180 deg about Y so the creature faces -Z (FromSoftware), the
animator's offset from the prefab root (Visual) kept, feet at the prefab origin.
Also: the VisEquipment loadout (held items, helmets, skinned armour), clips retimed by state speed and the clips' own
Speed events, root motion of generic rigs (the lab's stepped evaluation), "Loco Walk" / "Loco Run" at Character
speed / runSpeed from the Movement blend tree (or the flight loop for flyers), foot plants, each weapon's clip / hit
time / origin joint (state chains such as bow draw -> recoil stitched into one clip, random-animation variants),
roster hover_m for flyers, CharacterTimedDestruction.
"""
import argparse
import json
import math
import subprocess
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "ror2"))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "minecraft"))
from vh_env import OUT, ROOT  # noqa: E402
import vh_unity as vu  # noqa: E402
import vh_items  # noqa: E402
import vh_controller  # noqa: E402
import ror2_unity as u  # noqa: E402
from ror2_extract import R180, unit_columns, texture_image, material_info, write_dds, tex_name  # noqa: E402
from hk_spline_encode import encode_clip  # noqa: E402

FPS = 30
FEET = {"leftfoot", "rightfoot", "l_foot", "r_foot", "foot.l", "foot.r", "foot_l", "foot_r"}


def roster():
    return json.loads((ROOT / "data/valheim_roster.json").read_text())


class LabRig:
    """Bones as the lab recorded them (paths under the Animator), Unity locals -> Nightreign model space."""

    def __init__(self, lab, mdl_matrix):
        self.paths = [b["path"] for b in lab["bones"]]
        self.parent_of = {b["path"]: b["parent"] for b in lab["bones"]}
        self.bones = ["Master"] + self.paths
        self.index = {p: i for i, p in enumerate(self.bones)}
        seen, self.names = {}, []
        for p in self.bones:
            n = p.rsplit("/", 1)[-1]
            k = seen.get(n, 0)
            seen[n] = k + 1
            self.names.append(n if k == 0 else f"{n}_{k}")
        self.mdl_matrix = mdl_matrix
        self.scale = float(np.cbrt(abs(np.linalg.det(mdl_matrix[:3, :3]))))

    @staticmethod
    def local(v):
        return u.trs(tuple(v[0:3]), tuple(v[3:7]), tuple(v[7:10]))

    def bone_parent(self, i):
        p = self.parent_of[self.bones[i]]
        return self.index[p] if p else 0

    def world(self, pose):
        """Model-space matrices: Master, then every bone from its lab local [p, q, s]."""
        out = [np.eye(4)]
        for i, p in enumerate(self.paths, 1):
            parent = self.parent_of[p]
            base = out[self.index[parent]] if parent else self.mdl_matrix
            out.append(base @ self.local(pose[i - 1]))
        return out

    def nr_locals(self, worlds):
        normalized = []
        for m in worlds:
            n = m.copy()
            n[:3, :3] = unit_columns(m[:3, :3])
            normalized.append(n)
        normalized[0] = np.eye(4)
        out = [((0.0, 0.0, 0.0), (0.0, 0.0, 0.0, 1.0), (1.0, 1.0, 1.0))]
        for i in range(1, len(self.bones)):
            local = np.linalg.inv(normalized[self.bone_parent(i)]) @ normalized[i]
            t, q, s = u.decompose(local)
            out.append((tuple(map(float, t)), tuple(map(float, q)), tuple(map(float, s))))
        return out, normalized


def find(root, path):
    for go, _ in vu.walk(root):
        if u.path_of(go, root) == path:
            return go
    raise KeyError(path)


def component(go, type_name):
    for c in vu.components(go):
        r = c.deref()
        if r.type.name == type_name:
            return r
    return None


ITEM_TYPES_VISIBLE = {3, 4, 5, 6, 7, 11, 14, 15, 17, 19, 20, 22}


def loadout(cfg, root, env):
    """[(item GameObject, item type)] the creature spawns with (Humanoid.GiveDefaultItems): its default items, the
    roster pick of the random weapons ("random_weapon" index) and of the random sets ("weapon_set")."""
    hum = vu.script_reader(root, "Humanoid")
    if hum is None:
        return []
    t = hum.read_typetree()
    ptrs = list(t.get("m_defaultItems", []))
    if t.get("m_randomWeapon"):
        ptrs.append(t["m_randomWeapon"][int(cfg.get("random_weapon", 0))])
    if t.get("m_randomSets"):
        ptrs += t["m_randomSets"][int(cfg.get("weapon_set", 0))]["m_items"]
    out = []
    for ptr in ptrs:
        go = vh_items.deref_go(hum, ptr)
        idr = vu.script_reader(go, "ItemDrop") if go is not None else None
        if idr is not None:
            itype = int(idr.read_typetree()["m_itemData"]["m_shared"].get("m_itemType", 0))
            if itype in ITEM_TYPES_VISIBLE:
                out.append((go, itype))
    return out


def safe_deref(ptr):
    """A material pointer, or None when it is empty or names a file outside the bundles (unity default resources)."""
    try:
        return ptr.deref() if getattr(ptr, "m_PathID", 0) else None
    except Exception:  # noqa: BLE001
        return None


def write_bc7_srgb(img, path):
    import mc_extract
    return mc_extract._bc7_srgb(img, path)


def extract(key, relab=False):
    cfg = roster()["mobs"][key]
    out = OUT / key
    (out / "textures").mkdir(parents=True, exist_ok=True)
    (out / "clips").mkdir(parents=True, exist_ok=True)
    for old in (out / "clips").glob("*.json"):
        old.unlink()
    lab_key = cfg.get("lab_key", key)  # roster variants of one prefab (Skeleton / Skeleton Archer) share its sampling
    lab_path = OUT / lab_key / "lab_anims.json"
    if relab or not lab_path.exists():
        subprocess.run([sys.executable, str(ROOT / "tools/reflab/valheim/vhlab.py"), "sample", cfg["prefab"], lab_key], check=True)
    lab = json.loads(lab_path.read_text())
    env = vu.load_for(cfg["prefab"])
    root = vu.prefab(env, cfg["prefab"])
    animator_go = find(root, lab["animator"])
    scale = float(cfg.get("model_scale", 1.0))
    mdl_matrix = R180 @ np.diag([scale, scale, scale, 1.0]) @ u.world_matrix(animator_go, stop=root)
    rig = LabRig(lab, mdl_matrix)
    rest_worlds = rig.world(lab["rest"])
    rest_locals, rest_norm = rig.nr_locals(rest_worlds)
    (out / "skeleton.json").write_text(json.dumps({"bones": [
        {"name": rig.names[i], "path": p, "lock_translation": False, "parent": -1 if i == 0 else rig.bone_parent(i),
         "t": [*rest_locals[i][0], 0.0], "r": list(rest_locals[i][1]), "s": [*rest_locals[i][2], 0.0]} for i, p in enumerate(rig.bones)],
        "model_scale": rig.scale, "source": "Valheim (Unity 6)"}, indent=1))

    # ---- renderers: the LODGroup's first level when there is one, else every enabled skinned renderer
    lod_names = None
    lodg = component(animator_go, "LODGroup")
    if lodg is not None:
        lods = lodg.read_typetree().get("m_LODs", [])
        if lods:
            lod_names = set()
            for r in lods[0]["renderers"]:
                try:
                    lod_names.add(lodg.assets_file.objects[r["renderer"]["m_PathID"]].read().m_GameObject.read().m_Name)
                except Exception:  # noqa: BLE001
                    pass
    from UnityPy.helpers.MeshHelper import MeshHandler
    meshes, materials, textures = [], [], {}
    bone_by_name = {}
    for i, p_ in enumerate(rig.bones):
        bone_by_name.setdefault(p_.rsplit("/", 1)[-1], i)

    def material_entry(mat):
        name, tex, floats, colors = material_info(mat)
        cut = floats.get("_Cutoff")
        if key == "bonemass" and "mud" in name.lower():
            cut = None  # its albedo alpha is not a cutout mask: alpha-testing it at 0.815 punched holes in the body (owner test 2026-12-13)
        entry = {"name": tex_name(f"vh_{key}_{name}"), "albedo": None, "normal": None, "emissive": None, "cull": floats.get("_Cull", 2),
                 "alpha_cutoff": None}
        for slot, role in (("_MainTex", "albedo"), ("_BumpMap", "normal"), ("_EmissionMap", "emissive")):
            ptr = tex.get(slot)
            if not ptr or not ptr.get("m_PathID"):
                continue
            try:
                reader = mat.assets_file.objects[ptr["m_PathID"]] if ptr["m_FileID"] == 0 else None
                if reader is None:
                    ext = mat.assets_file.externals[ptr["m_FileID"] - 1].path.rsplit("/", 1)[-1].lower()
                    target = next((f for n, f in env.cabs.items() if n.lower() == ext), None)
                    reader = target.objects[ptr["m_PathID"]] if target else None
            except Exception:  # noqa: BLE001
                reader = None
            if reader is None:
                continue
            if role == "emissive" and max(colors.get("_EmissionColor", (0, 0, 0, 0))[:3]) <= 0:
                continue
            tname = tex_name(f"{cfg['dst']}_{reader.peek_name()}")
            if tname not in textures:
                img = texture_image(reader, normal=(role == "normal"))
                if role == "albedo" and cut is not None and img.getextrema()[3][0] < 250:
                    textures[tname] = write_bc7_srgb(img, out / "textures" / f"{tname}.dds")  # alpha-tested (hair)
                else:
                    textures[tname] = write_dds(img, out / "textures" / f"{tname}.dds", "n" if role == "normal" else "a")
            if role == "albedo" and cut is not None and textures[tname].get("format", "").startswith("BC7"):
                entry["alpha_cutoff"] = float(cut)
            entry[role] = tname
        return entry if entry["albedo"] else None

    def add_mesh(label, h, per_vertex, bi, bw, mats):
        """One renderer: vertices posed by `per_vertex` (model-space matrices), split by material."""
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

    body_bones = []  # the body renderer's bone array: armour renderers are given it as is (VisEquipment.AttachItem)

    def add_skinned(label, smr_reader, bone_of=None):
        smr = smr_reader.read()
        mesh = smr.m_Mesh.read()
        h = MeshHandler(mesh)
        h.process()
        bindposes = [u.unity_matrix(b) for b in mesh.m_BindPose]
        if bone_of is None:
            bone_index = body_bones[:len(bindposes)] + [0] * max(0, len(bindposes) - len(body_bones))
        else:
            bone_index = [bone_of(b.read().m_GameObject.read()) for b in smr.m_Bones]
            if not body_bones:
                body_bones.extend(bone_index)
        n = len(h.m_Vertices)
        weights = h.m_BoneWeights or [(1.0, 0.0, 0.0, 0.0)] * n
        indices = h.m_BoneIndices or [(0, 0, 0, 0)] * n
        skin_m = np.array([rest_worlds[bone_index[k]] @ bp for k, bp in enumerate(bindposes)])
        idx = np.array([(list(ix) + [0, 0, 0, 0])[:4] for ix in indices])
        wts = np.array([(list(ws) + [0, 0, 0, 0])[:4] for ws in weights], dtype=float)
        wts /= np.maximum(wts.sum(1, keepdims=True), 1e-9)
        per_vertex = np.einsum("nj,njab->nab", wts, skin_m[idx])
        bi = [([bone_index[i] if w > 0 else 0 for i, w in zip(ix, ws)] + [0, 0, 0, 0])[:4] for ix, ws in zip(indices, weights)]
        add_mesh(label, h, per_vertex, bi, wts.tolist(), [safe_deref(m) for m in smr.m_Materials])

    def add_rigid(label, node, stop, bone):
        """A MeshFilter + MeshRenderer held by `bone` (a VisEquipment attach point). AttachItem parents the item's
        "attach" with SetParent(joint) - world scale kept - then zeroes its local position / rotation: the joint's
        position and rotation, the attach's own scale, then the meshes as under it in the item."""
        mf, mr = component(node, "MeshFilter"), component(node, "MeshRenderer")
        if mf is None or mr is None or not mr.read_typetree().get("m_Enabled", 1):
            return
        try:
            mesh = mf.read().m_Mesh.read()
        except Exception as e:  # noqa: BLE001  (Unity built-in meshes - unity default resources - are not in the bundles)
            print(f"skip {label}: {e}", flush=True)
            return
        h = MeshHandler(mesh)
        h.process()
        st = u.transform(stop).m_LocalScale
        m = rest_norm[bone] @ np.diag([scale * st.x, scale * st.y, scale * st.z, 1.0]) @ (u.world_matrix(node, stop=stop) if node is not stop else np.eye(4))
        n = len(h.m_Vertices)
        add_mesh(label, h, np.tile(m, (n, 1, 1)), [[bone, 0, 0, 0]] * n, [[1.0, 0.0, 0.0, 0.0]] * n,
                 [safe_deref(x) for x in mr.read().m_Materials])

    # ---- body: the LODGroup's first level when there is one, else every enabled skinned renderer
    lod_names = None
    lodg = component(animator_go, "LODGroup")
    if lodg is not None:
        lods = lodg.read_typetree().get("m_LODs", [])
        if lods:
            lod_names = set()
            for r in lods[0]["renderers"]:
                try:
                    lod_names.add(lodg.assets_file.objects[r["renderer"]["m_PathID"]].read().m_GameObject.read().m_Name)
                except Exception:  # noqa: BLE001
                    pass
    for go, _ in vu.walk(animator_go):
        smr_r = component(go, "SkinnedMeshRenderer")
        if smr_r is None:
            continue
        t_ = smr_r.read_typetree()
        if not t_["m_Mesh"]["m_PathID"] or not t_.get("m_Enabled", 1) or not go.m_IsActive:
            continue
        if lod_names is not None and go.m_Name not in lod_names:
            continue
        add_skinned(go.m_Name, smr_r, lambda g: rig.index[u.path_of(g, animator_go)])  # the first is the body model

    # ---- equipment (VisEquipment): the loadout's held items on the hand attach points, helmets on the head one,
    # armour skinned to the body's bones by name (VisEquipment.AttachArmor)
    vis = None
    for go, _ in vu.walk(root):
        vis = vu.script_reader(go, "VisEquipment")
        if vis is not None:
            break
    attach = {}
    if vis is not None:
        vt = vis.read_typetree()
        for slot in ("m_rightHand", "m_leftHand", "m_helmet"):
            ptr = vt.get(slot)
            obj = vis.assets_file.objects.get(ptr["m_PathID"]) if ptr and ptr.get("m_PathID") and ptr["m_FileID"] == 0 else None
            if obj is not None:
                path = u.path_of(obj.read().m_GameObject.read(), animator_go)
                if path in rig.index:
                    attach[slot] = rig.index[path]
    held = set()  # one visible item per hand (VisEquipment shows the equipped one; the Troll's two log attacks share a log)
    for go, itype in loadout(cfg, root, env):
        slot = {4: "m_leftHand", 5: "m_leftHand", 22: "m_leftHand", 6: "m_helmet"}.get(itype, "m_rightHand" if itype in (3, 14, 15, 19, 20) else None)
        has_attach = any(n.m_Name == "attach" for n, _ in vu.walk(go))
        if has_attach and slot in held:
            continue
        if has_attach:
            held.add(slot)
        for node, _ in vu.walk(go):
            if node.m_Name == "attach" and slot in attach:
                for sub, _ in vu.walk(node):
                    if sub.m_IsActive:
                        add_rigid(f"{go.m_Name}/{sub.m_Name}", sub, node, attach[slot])
            elif node.m_Name == "attach_skin":
                for sub, _ in vu.walk(node):
                    smr_r = component(sub, "SkinnedMeshRenderer")
                    if smr_r is not None and sub.m_IsActive:
                        add_skinned(f"{go.m_Name}/{sub.m_Name}", smr_r)

    # FLVER bind pose = the normalized rest pose
    nodes = []
    for i in range(len(rig.bones)):
        parent = -1 if i == 0 else rig.bone_parent(i)
        local = rest_norm[i] if parent < 0 else np.linalg.inv(rest_norm[parent]) @ rest_norm[i]
        t, q, s = u.decompose(local)
        nodes.append({"name": rig.names[i], "parent": parent, "t": t.tolist(), "q": q.tolist(), "s": s.tolist()})

    # ---- dummies: head, chest (lock-on), hands, eye
    def bone_point(names):
        for n in names:
            for i, p in enumerate(rig.bones):
                if p.rsplit("/", 1)[-1].lower() == n.lower():
                    return i, rest_norm[i][:3, 3]
        return None
    dummies, dummy_names = [], {}
    for did, name, cands in ((100, "Head", ["Head", "head"]), (101, "Chest", ["Spine2", "Spine1", "Spine", "Chest", "spine"]),
                             (102, "RightHand", ["RightHand", "Hand.R", "hand_R"]), (103, "LeftHand", ["LeftHand", "Hand.L", "hand_L"])):
        hit = bone_point(cands)
        if hit is None:
            continue
        i, pnt = hit
        dummies.append({"id": did, "name": name, "bone": i, "position": [round(float(c), 4) for c in pnt], "forward": [0.0, 0.0, -1.0], "up": [0.0, 1.0, 0.0]})
        dummy_names[name] = did
    height = max((max(p[1] for p in m["positions"]) for m in meshes), default=2.0)
    if "Chest" not in dummy_names:  # generic rigs (Blob, roots): lock on to the bone nearest the body's middle
        i = min(range(1, len(rig.bones)), key=lambda k: abs(float(rest_norm[k][1, 3]) - height * 0.5))
        dummies.append({"id": 101, "name": "Chest", "bone": i, "position": [round(float(c), 4) for c in rest_norm[i][:3, 3]],
                        "forward": [0.0, 0.0, -1.0], "up": [0.0, 1.0, 0.0]})
        dummy_names["Chest"] = 101
    model = {"dst": cfg["dst"], "nodes": nodes, "meshes": meshes, "materials": materials, "textures": textures, "dummies": dummies,
             "dummy_names": dummy_names, "model_scale": rig.scale, "nr_scale": scale, "body_fx": [], "model_prefab": root.m_Name,
             "height_m": round(float(height), 3)}
    (out / "model.json").write_text(json.dumps(model))

    # ---- gameplay: character / AI fields, weapons, controller (triggers -> states -> clips)
    scripts = vu.scripts(root)
    hum = scripts.get("Humanoid") or scripts.get("Character") or {}
    ai = scripts.get("MonsterAI") or scripts.get("AnimalAI") or {}
    ctl = vh_controller.controller(cfg["prefab"], env)
    weapons = vh_items.weapons(cfg["prefab"], env)
    capsule = component(root, "CapsuleCollider")
    cap = capsule.read_typetree() if capsule else {}
    keep_h = ("m_name", "m_faction", "m_boss", "m_health", "m_speed", "m_walkSpeed", "m_runSpeed", "m_turnSpeed", "m_runTurnSpeed", "m_flying",
              "m_flySlowSpeed", "m_flyFastSpeed", "m_flyTurnSpeed", "m_acceleration", "m_staggerWhenBlocked", "m_staggerDamageFactor",
              "m_damageModifiers", "m_deathAnimation", "m_hoverOffset")
    gameplay = {"character": {k[2:]: hum.get(k) for k in keep_h if k in hum},
                "ai": {k[2:]: v for k, v in ai.items() if k.startswith("m_") and not isinstance(v, (dict, list))},
                "capsule": {"radius": cap.get("m_Radius"), "height": cap.get("m_Height"), "center": cap.get("m_Center")},
                "weapons": weapons, "controller": {"params": ctl["params"], "layers": [{**l, "states": [{k: v for k, v in s.items() if k != "transitions"}
                                                                                                        for s in l["states"]]} for l in ctl["layers"]]},
                "triggers": {k: [{"state": s, "clips": c} for _, s, c in v] for k, v in vh_controller.trigger_clips(ctl).items()}}
    ctd = scripts.get("CharacterTimedDestruction")
    if ctd:
        gameplay["timed_destruction"] = [ctd.get("m_timeoutMin"), ctd.get("m_timeoutMax")]
    (out / "gameplay.json").write_text(json.dumps(gameplay, indent=1, default=str))

    # ---- clips: every lab clip at its state's speed (Unity plays a state's clip at state speed), plus a death fall
    # a clip plays at the speed of the state it is used in; states that hold a pose (Elder "Check sleeping": 0.01) do
    # not count - the fastest state that really plays it wins
    state_speed = {}
    for layer in ctl["layers"]:
        for s in layer["states"]:
            sp = float(s["speed"] or 1.0)
            if sp < 0.05:
                continue
            for c in s["clips"]:
                if c["clip"] and sp > state_speed.get(c["clip"], 0.0):
                    state_speed[c["clip"]] = sp
    loco = cfg.get("loco", {})
    char = gameplay["character"]
    travel = {}  # the source clips play in place; the "Loco Walk" / "Loco Run" variants below carry the travel
    manifest, meta = [], {}
    by_name = {c["name"]: c for c in lab["clips"]}
    anim_id = 3000

    feet = [i for i, p in enumerate(rig.bones) if p.rsplit("/", 1)[-1].lower() in FEET]

    hover = float(cfg.get("hover_m", 0.0))  # flyers: held this far above the ground (bat height, as the Minecraft flyers)
    lift = np.eye(4)
    lift[1, 3] = hover

    def emit(aid, name, frames_unity, duration, loop, events, travel_mps=0.0, master=None, root=None):
        frames, heights = [], []
        for f, pose in enumerate(frames_unity):
            worlds = rig.world(pose)
            m = lift @ master(f, len(frames_unity)) if master is not None else lift
            if master is not None or hover:
                worlds = [worlds[0]] + [m @ w for w in worlds[1:]]
            frames.append(rig.nr_locals(worlds)[0])
            heights.append([float(worlds[i][1, 3]) for i in feet])
        # foot plants of a travelling cycle (FootStep: a step as each foot comes down): each foot's lowest frame
        steps = sorted(round(int(np.argmin([h[k] for h in heights])) / FPS, 3) for k in range(len(feet))) if travel_mps > 0 and feet else []
        enc = encode_clip(frames, FPS, aid, cfg["dst"])
        enc["source_entry"] = name
        (out / "clips" / f"{aid}.json").write_text(json.dumps(enc))
        manifest.append({"anim_id": aid, "duration": enc["duration"], "source_entry": name, "status": "ok"})
        meta[str(aid)] = {"name": name, "duration": enc["duration"], "loop": loop, "travel_mps": round(travel_mps, 4),
                          "travel_dir": [0.0, -1.0], "events": events, **({"steps": steps} if steps else {}),
                          **({"root_motion": root} if root else {})}
        print(f"clip {aid} {name}: {enc['duration']:.2f} s{' loop' if loop else ''}{' events ' + str(events) if events else ''}", flush=True)

    lab_fps = float(lab.get("fps", FPS))
    timed = {}
    for c in lab["clips"]:
        # playback rate = the state's speed x animator.speed, which the clip's own "Speed" events set (CharacterAnimEvent
        # .Speed: the attacks' wind-up slow, strike fast); outside an attack Valheim resets animator.speed to 1
        speed = state_speed.get(c["name"], 1.0) or 1.0
        segs = [(0.0, 1.0)]
        for e in sorted(c["events"], key=lambda e: e["time"]):
            if e["function"] == "Speed" and e.get("float", 0) > 0:
                segs = [s_ for s_ in segs if s_[0] < e["time"] - 1e-6] + [(e["time"], float(e["float"]))]
        bounds, real = [], 0.0  # (clip start, clip end, real start, rate)
        for i, (t0, rate) in enumerate(segs):
            t1 = segs[i + 1][0] if i + 1 < len(segs) else c["length"]
            r = speed * rate
            bounds.append((t0, t1, real, r))
            real += (t1 - t0) / r
        length = real

        def clip_time(t_real):
            for t0, t1, r0, r in bounds:
                if t_real <= r0 + (t1 - t0) / r + 1e-9:
                    return min(t1, t0 + (t_real - r0) * r)
            return c["length"]

        def real_time(t_clip):
            for t0, t1, r0, r in bounds:
                if t_clip <= t1 + 1e-9:
                    return r0 + (t_clip - t0) / r
            return length
        src = c["frames"]
        n = max(2, int(round(length * FPS)) + 1)
        frames = []
        for f in range(n):  # linear between the lab's samples
            x = min(len(src) - 1.0, clip_time(f / FPS) * lab_fps)
            a, b = int(math.floor(x)), min(len(src) - 1, int(math.floor(x)) + 1)
            k = x - a
            if k < 1e-4:
                frames.append(src[a])
            else:
                frames.append([[pa[j] + (pb[j] - pa[j]) * k for j in range(10)] for pa, pb in zip(src[a], src[b])])
        events = [{"time": round(real_time(e["time"]), 4), "function": e["function"], "string": e["string"], "float": e.get("float", 0)}
                  for e in c["events"]]
        # root motion (generic rigs: the lab's stepped evaluation moved the Animator transform): Nightreign model space
        # (R180: forward -Z), cumulative per frame; the engine moves the character controller by it
        root = None
        track = c.get("root")
        if track and max(abs(v) for fr in track for v in fr[:3]) > 0.05:
            rot = R180[:3, :3] * scale
            root = []
            for f in range(n):
                x = min(len(track) - 1.0, clip_time(f / FPS) * lab_fps)
                a, b = int(math.floor(x)), min(len(track) - 1, int(math.floor(x)) + 1)
                k = x - a
                d = np.array([track[a][j] + (track[b][j] - track[a][j]) * k for j in range(3)])
                q = track[b] if k > 0.5 else track[a]
                yaw = 2 * math.atan2(q[4], q[6])  # about up (Unity y): turn-in-place clips
                m = rot @ d
                root.append([round(float(m[0]), 4), round(float(m[1]), 4), round(float(m[2]), 4), round(-yaw, 4)])
        emit(anim_id, c["name"], frames, length, c["loop"], events, travel.get(c["name"], 0.0), root=root)
        timed[c["name"]] = (frames, events)
        anim_id += 1
    # locomotion as Valheim moves: Character speed (walk) / runSpeed (run) on the Movement blend tree - the child nearest
    # that forward_speed (alerted column for a 2D tree keyed on "idle"), played at its time scale x speed / position, so
    # the cadence matches the travel; idle = the child at the origin
    lab_len = {c_["name"]: c_["length"] for c_ in lab["clips"]}
    by_lab = {c_["name"]: c_ for c_ in lab["clips"]}
    movement = next((st for layer in ctl["layers"] for st in layer["states"] if isinstance(st["blend"], list) and st["blend"][1] == "forward_speed"
                     and st["name"] == cfg.get("movement_state", "Movement")), None)
    if movement is None:
        movement = next((st for layer in ctl["layers"] for st in layer["states"] if isinstance(st["blend"], list) and st["blend"][1] == "forward_speed"
                         and st["name"].startswith("Movement")), None)
    loco_auto = {}
    if movement is not None:
        kids = [k for k in movement["clips"] if isinstance(k["threshold"], list) and k["clip"] in by_lab]
        column = 0.0
        idle_kid = next((k for k in kids if abs(k["threshold"][0] - column) < 1e-3 and abs(k["threshold"][1]) < 1e-3), None)
        if idle_kid is None:  # an idle subtree at the origin: its first leaf
            idle_kid = next((k for k in movement["clips"] if not isinstance(k["threshold"], list) and k["clip"] in by_lab), None)
        if idle_kid:
            loco_auto["idle"] = idle_kid["clip"]
        for role, speed in (("Walk", float(char.get("speed") or 0)), ("Run", float(char.get("runSpeed") or 0))):
            moving = [k for k in kids if abs(k["threshold"][0] - column) < 1e-3 and k["threshold"][1] > 0]
            if not moving or speed <= 0:
                continue
            k = min(moving, key=lambda k_: abs(k_["threshold"][1] - speed))
            scale = (lab_len[k["clip"]] / k["duration"]) if k.get("duration") else 1.0
            rate = scale * speed / k["threshold"][1]
            src = by_lab[k["clip"]]["frames"]
            length = lab_len[k["clip"]] / rate
            n = max(2, int(round(length * FPS)) + 1)
            frames = []
            for f in range(n):
                x = min(len(src) - 1.0, f / FPS * rate * lab_fps)
                a_, b_ = int(math.floor(x)), min(len(src) - 1, int(math.floor(x)) + 1)
                kk = x - a_
                frames.append(src[a_] if kk < 1e-4 else [[pa[j] + (pb[j] - pa[j]) * kk for j in range(10)] for pa, pb in zip(src[a_], src[b_])])
            name = f"Loco {role}"
            emit(anim_id, name, frames, length, True, [], speed)
            print(f"  {name}: {k['clip']} at {k['threshold'][1]} m/s x{rate:.2f} -> {speed} m/s", flush=True)
            loco_auto[role.lower()] = name
            anim_id += 1
    # flyers without a ground blend tree (Deathsquito): their flight loop travels at flySlowSpeed / flyFastSpeed
    # (Character.UpdateFlying), idle = the same loop hovering
    if (movement is None or char.get("flying")) and not loco_auto.get("walk"):
        fly = cfg.get("fly_clip") or next((c_["name"] for c_ in lab["clips"] if c_["loop"]), lab["clips"][0]["name"])
        src = by_lab[fly]["frames"]
        speed_state = state_speed.get(fly, 1.0) or 1.0
        length = lab_len[fly] / speed_state
        n = max(2, int(round(length * FPS)) + 1)
        frames = []
        for f in range(n):
            x = min(len(src) - 1.0, f / FPS * speed_state * lab_fps)
            a_, b_ = int(math.floor(x)), min(len(src) - 1, int(math.floor(x)) + 1)
            kk = x - a_
            frames.append(src[a_] if kk < 1e-4 else [[pa[j] + (pb[j] - pa[j]) * kk for j in range(10)] for pa, pb in zip(src[a_], src[b_])])
        for role, speed in (("Walk", float(char.get("flySlowSpeed") or 5)), ("Run", float(char.get("flyFastSpeed") or 10))):
            name = f"Loco {role}"
            emit(anim_id, name, frames, length, True, [], speed)
            loco_auto[role.lower()] = name
            anim_id += 1
        loco_auto["idle"] = fly
        print(f"  flyer: {fly} at {char.get('flySlowSpeed')} / {char.get('flyFastSpeed')} m/s", flush=True)
    gameplay["loco_auto"] = loco_auto
    # flyers that also walk (Moder: m_flying at spawn, BaseAI.m_randomFly takes off / lands): the capsule stays on the
    # ground, so the flight clips are baked lifted by the flight altitude (BaseAI.MoveTo keeps a flyer flyAltitudeMin above
    # the ground): Movement_Flying children at flySlowSpeed / flyFastSpeed, the takeoff rising, the landing falling
    # (Character.Land: gravity, then the Land state), and the flying attacks (items with aiWhenFlying)
    fly_state = next((st for layer in ctl["layers"] for st in layer["states"] if st["name"] == "Movement_Flying"), None)
    if char.get("flying") and fly_state is not None and movement is not None and movement["name"] != "Movement_Flying":
        lift_h = float(cfg.get("fly_lift_m", gameplay["ai"].get("flyAltitudeMin") or 10.0))

        def lifted(h):
            m = np.eye(4)
            m[1, 3] = h
            return m

        def resample(name, rate):
            src_, n_ = by_lab[name]["frames"], max(2, int(round(lab_len[name] / rate * FPS)) + 1)
            out_ = []
            for f in range(n_):
                x = min(len(src_) - 1.0, f / FPS * rate * lab_fps)
                a_, b_ = int(math.floor(x)), min(len(src_) - 1, int(math.floor(x)) + 1)
                kk = x - a_
                out_.append(src_[a_] if kk < 1e-4 else [[pa[j] + (pb[j] - pa[j]) * kk for j in range(10)] for pa, pb in zip(src_[a_], src_[b_])])
            return out_
        kids = [k for k in fly_state["clips"] if isinstance(k["threshold"], list) and k["clip"] in by_lab]
        flight = {"lift": lift_h, "attacks": {}}
        hover_kid = min(kids, key=lambda k: abs(k["threshold"][1]))
        fr = resample(hover_kid["clip"], 1.0)
        emit(anim_id, "Fly Idle", fr, (len(fr) - 1) / FPS, True, [], master=lambda f, n: lifted(lift_h))
        flight["idle"] = "Fly Idle"
        anim_id += 1
        for role, speed in (("Walk", float(char.get("flySlowSpeed") or 5)), ("Run", float(char.get("flyFastSpeed") or 10))):
            moving = [k for k in kids if k["threshold"][1] > 0]
            k = min(moving, key=lambda k_: abs(k_["threshold"][1] - speed))
            fr = resample(k["clip"], 1.0)
            emit(anim_id, f"Fly {role}", fr, (len(fr) - 1) / FPS, True, [], speed, master=lambda f, n: lifted(lift_h))
            flight[role.lower()] = f"Fly {role}"
            anim_id += 1
        for trig, role in (("fly_takeoff", "takeoff"), ("fly_land", "land")):
            st_ = next((t["state"] for t in gameplay["triggers"].get(trig, [])), None)
            st_ = next((s_ for layer in ctl["layers"] for s_ in layer["states"] if s_["name"] == st_), None)
            if st_ is None or not st_["clips"] or st_["clips"][0]["clip"] not in by_lab:
                continue
            fr = resample(st_["clips"][0]["clip"], float(st_["speed"] or 1.0))
            if role == "takeoff":  # rises to the flight altitude over the clip (eased out)
                emit(anim_id, "Fly TakeOff", fr, (len(fr) - 1) / FPS, False, [],
                     master=lambda f, n: lifted(lift_h * (1 - (1 - f / max(1, n - 1)) ** 2)))
            else:  # free fall from the altitude on the hover pose (sqrt(2h/g)), then the Land clip on the ground
                fall_n = int(round(math.sqrt(2 * lift_h / 9.81) * FPS)) + 1
                hov = resample(hover_kid["clip"], 1.0)
                frames_l = [hov[f % len(hov)] for f in range(fall_n)] + fr
                emit(anim_id, "Fly Land", frames_l, (len(frames_l) - 1) / FPS, False, [],
                     master=lambda f, n: lifted(lift_h * max(0.0, 1 - (f / max(1, fall_n - 1)) ** 2)))
            flight[role] = f"Fly {role.title() if role == 'land' else 'TakeOff'}"
            anim_id += 1
        for item in [i for i in weapons.get("default", []) if i and i.get("aiWhenFlying") and i.get("attack")]:
            trig = item["attack"].get("attackAnimation") or ""
            cl = next((c_ for t in gameplay["triggers"].get(trig, []) for c_ in t["clips"] if c_ in timed), None)
            if cl and f"Fly {cl}" not in flight["attacks"].values():
                fr, ev = timed[cl]
                emit(anim_id, f"Fly {cl}", fr, (len(fr) - 1) / FPS, False, ev, master=lambda f, n: lifted(lift_h))
                flight["attacks"][cl] = f"Fly {cl}"
                anim_id += 1
        gameplay["flight"] = flight
        print(f"  flight: lifted {lift_h} m, {flight}", flush=True)
    # every weapon item: the clip its trigger plays, the hit event (Attack.OnAttackTrigger) and where the attack starts
    # then - the attackOriginJoint bone at that moment, else the feet (model space: forward -Z, right -X)
    points = {}
    all_items = [i for i in weapons.get("default", []) + weapons.get("random_weapon", []) +
                 [x for st in weapons.get("sets", []) for x in st["items"]] if i and i.get("attack")]
    def has_hit(name):
        return name in timed and any(e["function"] in ("OnAttackTrigger", "Hit") for e in timed[name][1])

    def chained(trigger):
        """A triggered state without the hit (Skeleton bow_idle: the draw loop) flows by exit time into the one with it
        (Bow Aim Recoil): the states in order with the time spent in each (exit time x length), the last played whole."""
        for layer in ctl["layers"]:
            by_state = {st["name"]: st for st in layer["states"]}
            for t in gameplay["triggers"].get(trigger, []):
                st, chain = by_state.get(t["state"]), []
                for _ in range(4):
                    if st is None or not st["clips"] or st["clips"][0]["clip"] not in timed:
                        break
                    name = st["clips"][0]["clip"]
                    if has_hit(name):
                        return chain + [(name, None)]
                    nxt = next((tr for tr in st["transitions"] if tr.get("exit_time") is not None and
                                not any(cd["mode"] == "if" for cd in tr["conditions"])), None)
                    if nxt is None:
                        break
                    chain.append((name, float(nxt["exit_time"])))
                    st = by_state.get(nxt["to"])
        return None

    for item in all_items:
        a = item["attack"]
        trig = a.get("attackAnimation") or ""
        if trig not in gameplay["triggers"] and trig + "0" in gameplay["triggers"]:
            trig += "0"  # m_attackRandomAnimations: Humanoid.StartAttack triggers "<animation><random index>" - the first
        clips_t = [cl for t in gameplay["triggers"].get(trig, []) for cl in t["clips"] if cl in timed]
        clip_name = next((cl for cl in clips_t if has_hit(cl)), clips_t[0] if clips_t else None)
        if clip_name is None or item["prefab"] in points:
            continue
        if not has_hit(clip_name) and (chain := chained(trig)) and len(chain) > 1:
            frames_j, events_j, offset = [], [], 0.0
            for name, exit_time in chain:
                fr, ev = timed[name]
                keep = fr if exit_time is None else fr[:max(1, int(round(exit_time * (len(fr) - 1))) + 1)]
                events_j += [{**e, "time": round(e["time"] + offset, 4)} for e in ev if exit_time is None or e["time"] <= offset + len(keep) / FPS]
                frames_j += keep if not frames_j else keep[1:]
                offset = (len(frames_j) - 1) / FPS
            clip_name = " + ".join(n for n, _ in chain)
            if clip_name not in timed:
                emit(anim_id, clip_name, frames_j, (len(frames_j) - 1) / FPS, False, events_j)
                anim_id += 1
                timed[clip_name] = (frames_j, events_j)
        frames_c, events_c = timed[clip_name]
        hit = next((e["time"] for e in events_c if e["function"] in ("OnAttackTrigger", "Hit")), None)
        origin = [0.0, 0.0, 0.0]
        joint = a.get("attackOriginJoint") or ""
        if joint and hit is not None:
            bi = next((i for i, p_ in enumerate(rig.bones) if p_.rsplit("/", 1)[-1] == joint), None)
            if bi is not None:
                w = rig.world(frames_c[min(len(frames_c) - 1, int(round(hit * FPS)))])
                origin = [round(float(x), 4) for x in w[bi][:3, 3]]
        origin[1] = round(origin[1] + hover, 4)  # a flyer attacks from where it hovers
        points[item["prefab"]] = {"clip": clip_name, "hit_time": None if hit is None else round(hit, 4), "joint": joint, "origin": origin}
        # m_attackRandomAnimations: the other "<animation><i>" triggers, one picked at random per attack
        base = a.get("attackAnimation") or ""
        variants = []
        for i in range(1, int(a.get("attackRandomAnimations") or 0)):
            cl = next((c_ for t in gameplay["triggers"].get(f"{base}{i}", []) for c_ in t["clips"] if has_hit(c_)), None)
            if cl:
                h_ = next(e["time"] for e in timed[cl][1] if e["function"] in ("OnAttackTrigger", "Hit"))
                variants.append({"clip": cl, "hit_time": round(h_, 4)})
        if variants:
            points[item["prefab"]]["variants"] = variants
    gameplay["attack_points"] = points
    (out / "gameplay.json").write_text(json.dumps(gameplay, indent=1, default=str))
    # Valheim drops a ragdoll on death: a fall over sideways from the idle pose, 1.2 s (the body then poofs)
    idle = by_name.get(loco.get("idle") or loco_auto.get("idle")) or lab["clips"][0]
    pivot = np.eye(4)

    def fall(f, n):
        k = min(1.0, (f / max(1, n - 1)) ** 1.6)
        a = math.radians(90 * k)
        m = np.eye(4)
        m[:3, :3] = np.array([[math.cos(a), -math.sin(a), 0], [math.sin(a), math.cos(a), 0], [0, 0, 1]])
        m[1, 3] = -hover * k  # cancels the lift as it falls
        return m @ pivot
    n = int(1.2 * FPS) + 1
    emit(anim_id, "Death", [idle["frames"][0]] * n, 1.2, False, [], master=fall)
    anim_id += 1
    (out / "clips" / "manifest.json").write_text(json.dumps({"clips": manifest}, indent=1))
    (out / "clips.json").write_text(json.dumps(meta, indent=1))
    print(f"{key}: {len(rig.bones)} bones, {len(meshes)} meshes, {len(meta)} clips, height {model['height_m']} m -> {out}")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("key")
    p.add_argument("--lab", action="store_true", help="re-sample the animations in the reference lab")
    a = p.parse_args()
    extract(a.key, a.lab)
