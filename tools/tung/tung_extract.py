"""Convert TUNG's Tung Tung Tung Sahur (TungExtract exports) into the source format the native builder consumes.

    tools/.venv/Scripts/python.exe tools/tung/tung_extract.py

Inputs (extracted/tung/export, from tools/tung/TungExtract): body.json (SkeletalMesh T-Pose__1_, the one BP_TUNG's
CharacterMesh0 uses), bat.json (the nail bat BP_TUNG holds on RightHand), anim_<name>.json (every frame's local bone
transforms on T-Pose__1__Skeleton), tex/*.rgba (decoded textures). Writes extracted/tung/tung/ (never committed), the
same files as tools/valheim/vh_extract.py: skeleton.json model.json textures/*.dds clips/<id>.json + manifest.json
clips.json gameplay.json.

Space: BP_TUNG's own component transforms. CharacterMesh0 = yaw -90, scale 100, z -100 cm under the capsule centre
(capsule half height 100: the feet are on the actor's floor); actor space (cm, X forward, Y right, Z up, left handed)
-> Nightreign model space (m, Y up, facing -Z, left handed): (x, y, z) -> (-y, z, -x) / 100, feet at the origin.
Locomotion is BP_TUNG's BlendSpace1D "Speed" (Idle 0, Walking 150, Fast_Run 500) sampled at the two speeds the
blueprint sets: 333 (roaming, MaxWalkSpeed default) and 500 (chasing). The clips play in place in TUNG
(CharacterMovement moves the capsule); here the build gives them root motion at that speed.
"""
import json
import math
from pathlib import Path
import sys

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools/ror2"))
import ror2_unity as u  # noqa: E402
from ror2_extract import write_dds, unit_columns  # noqa: E402
from hk_spline_encode import encode_clip  # noqa: E402

SRC = ROOT / "extracted/tung/export"
OUT = ROOT / "extracted/tung/tung"
DST = "c6600"
FPS = 30
# BP_TUNG component templates (extracted/tung/json/.../BP_TUNG.json)
CAPSULE_HALF_HEIGHT_CM = 100.0
CAPSULE_RADIUS_CM = 34.0  # ACharacter default (BP_TUNG overrides only the half height)
MESH_YAW, MESH_SCALE, MESH_Z_CM = -90.0, 100.0, -100.0
BAT = {"bone": "RightHand", "t": (0.2531766, -0.12387021, 0.0025835421), "yaw": -180.0, "scale": 0.015}
ROAM_CMS, CHASE_CMS = 333.0, 500.0
JUMPSCARE_SCALE = 125.0 / MESH_SCALE  # BP_Player tuffy component scale vs BP_TUNG CharacterMesh0
BLEND = [("Idle", 0.0), ("Walking", 150.0), ("Fast_Run", 500.0)]

# UE actor space (cm) -> Nightreign model space (m)
P = np.array([[0.0, -1.0, 0.0, 0.0], [0.0, 0.0, 1.0, 0.0], [-1.0, 0.0, 0.0, 0.0], [0.0, 0.0, 0.0, 1.0]])


def ue_quat_mat(q):
    return u.quat_to_mat(q)  # FQuat is (x, y, z, w) like Unity; the matrix maths are the same


def ue_trs(t, q, s):
    m = np.eye(4)
    m[:3, :3] = ue_quat_mat(q) * np.asarray(s, dtype=float)[None, :]
    m[:3, 3] = t
    return m


def yaw(deg):
    """FRotator yaw: X turns toward Y (FRotationMatrix)."""
    a = math.radians(deg)
    m = np.eye(4)
    m[:2, :2] = [[math.cos(a), -math.sin(a)], [math.sin(a), math.cos(a)]]
    return m


def mesh_to_nr():
    """CharacterMesh0 component (mesh space -> actor cm), feet lifted to the origin, then the axis map and cm -> m."""
    comp = np.diag([MESH_SCALE, MESH_SCALE, MESH_SCALE, 1.0])
    comp = yaw(MESH_YAW) @ comp
    comp[2, 3] = MESH_Z_CM + CAPSULE_HALF_HEIGHT_CM
    return np.diag([0.01, 0.01, 0.01, 1.0]) @ P @ comp


def worlds(bones, local):
    out = []
    for i, b in enumerate(bones):
        m = ue_trs(*local[i])
        out.append(m if b["parent"] < 0 else out[b["parent"]] @ m)
    return out


def nr_locals(bones, ue_worlds, C):
    """[Master] + bones: Nightreign locals from mesh-space worlds (scale stripped, as vh_extract.LabRig.nr_locals)."""
    norm = [np.eye(4)]
    for w in ue_worlds:
        n = C @ w
        n[:3, :3] = unit_columns(n[:3, :3])
        norm.append(n)
    out = [((0.0, 0.0, 0.0), (0.0, 0.0, 0.0, 1.0), (1.0, 1.0, 1.0))]
    for i, b in enumerate(bones, 1):
        parent = 0 if b["parent"] < 0 else b["parent"] + 1
        t, q, s = u.decompose(np.linalg.inv(norm[parent]) @ norm[i])
        out.append((tuple(map(float, t)), tuple(map(float, q)), tuple(map(float, s))))
    return out, norm


def pose_of(frame):
    return [((r[0], r[1], r[2]), (r[3], r[4], r[5], r[6]), (r[7], r[8], r[9])) for r in frame]


def sample(anim, t):
    """Local pose at time t (s), looping, linear / nlerp between the source frames."""
    n = anim["frames"]
    length = (n - 1) / anim["fps"]
    x = (t % length) * anim["fps"] if length > 0 else 0.0
    i = min(int(x), n - 2) if n > 1 else 0
    f = x - i
    a, b = pose_of(anim["poses"][i]), pose_of(anim["poses"][min(i + 1, n - 1)])
    return blend([(a, 1.0 - f), (b, f)])


def blend(weighted):
    """FAnimationRuntime blend of local poses: weighted translation / scale, normalized weighted rotation (shortest arc)."""
    out = []
    for k in range(len(weighted[0][0])):
        t = sum(np.asarray(p[k][0]) * w for p, w in weighted)
        s = sum(np.asarray(p[k][2]) * w for p, w in weighted)
        q0 = np.asarray(weighted[0][0][k][1])
        q = np.zeros(4)
        for p, w in weighted:
            qi = np.asarray(p[k][1])
            q += qi * w * (1.0 if np.dot(qi, q0) >= 0 else -1.0)
        q /= max(np.linalg.norm(q), 1e-12)
        out.append((tuple(t), tuple(q), tuple(s)))
    return out


def blendspace(anims, speed):
    """BlendSpace1D at `speed`: the two neighbouring samples, playback length = their weighted lengths (normalized time)."""
    for (na, va), (nb, vb) in zip(BLEND, BLEND[1:]):
        if va <= speed <= vb:
            w = (speed - va) / (vb - va)
            break
    a, b = anims[na], anims[nb]
    la, lb = (a["frames"] - 1) / a["fps"], (b["frames"] - 1) / b["fps"]
    if w <= 1e-6:
        return la, lambda t: sample(a, t * la)
    if w >= 1 - 1e-6:
        return lb, lambda t: sample(b, t * lb)
    length = (1 - w) * la + w * lb
    return length, lambda t: blend([(sample(a, t * la), 1 - w), (sample(b, t * lb), w)])


def texture(name, kind, out_name, textures):
    meta = json.loads((SRC / "tex" / f"{name}.rgba.json").read_text())
    img = Image.open(SRC / "tex" / f"{name}.png")
    textures[out_name] = write_dds(img, OUT / "textures" / f"{out_name}.dds", kind)
    return meta


def extract():
    (OUT / "textures").mkdir(parents=True, exist_ok=True)
    (OUT / "clips").mkdir(parents=True, exist_ok=True)
    for old in (OUT / "clips").glob("*.json"):
        old.unlink()
    body = json.loads((SRC / "body.json").read_text())
    bones = body["bones"]
    C = mesh_to_nr()
    rest_local = [((b["t"]), (b["q"]), (b["s"])) for b in bones]
    rest_w = worlds(bones, rest_local)
    rest_nr, rest_norm = nr_locals(bones, rest_w, C)
    names = ["Master"] + [b["name"] for b in bones]
    parents = [-1] + [0 if b["parent"] < 0 else b["parent"] + 1 for b in bones]
    (OUT / "skeleton.json").write_text(json.dumps({"bones": [
        {"name": names[i], "path": names[i], "lock_translation": False, "parent": parents[i], "t": [*rest_nr[i][0], 0.0],
         "r": list(rest_nr[i][1]), "s": [*rest_nr[i][2], 0.0]} for i in range(len(names))], "model_scale": 1.0,
        "source": "TUNG (UE 5.8) T-Pose__1__Skeleton"}, indent=1))
    nodes = [{"name": names[i], "parent": parents[i], "t": list(rest_nr[i][0]), "q": list(rest_nr[i][1]), "s": list(rest_nr[i][2])}
             for i in range(len(names))]

    textures, materials, meshes = {}, [], []
    texture("sahur_0", "a", f"{DST}_tung_a", textures)
    texture("sahur_2", "n", f"{DST}_tung_n", textures)
    texture("bat_0", "a", f"{DST}_bat_a", textures)
    texture("bat_2", "n", f"{DST}_bat_n", textures)
    # MI_Default_Opaque_DS (glTF interchange, double sided) for both
    materials.append({"name": "tung_sahur", "albedo": f"{DST}_tung_a", "normal": f"{DST}_tung_n", "emissive": None, "cull": 0.0, "alpha_cutoff": None})
    materials.append({"name": "tung_nail_bat", "albedo": f"{DST}_bat_a", "normal": f"{DST}_bat_n", "emissive": None, "cull": 0.0, "alpha_cutoff": None})

    def add(section, mat, M, bone_of):
        pos = np.c_[np.array(section["positions"], dtype=float), np.ones(len(section["positions"]))] @ M.T
        lin = M[:3, :3]
        inv_t = np.linalg.inv(lin).T
        nrm = np.array(section["normals"], dtype=float) @ inv_t.T
        nrm /= np.maximum(np.linalg.norm(nrm, axis=1, keepdims=True), 1e-9)
        tan = np.array(section["tangents"], dtype=float)
        tdir = tan[:, :3] @ lin.T
        tdir /= np.maximum(np.linalg.norm(tdir, axis=1, keepdims=True), 1e-9)
        # UE's left-handed mesh space and this one are both left handed (proper rotation): the bitangent sign is kept
        tangents = np.c_[tdir, np.where(tan[:, 3] < 0, -1.0, 1.0)]
        bi, bw = bone_of(section)
        # UE UVs: (0, 0) top left, as DirectX / FromSoftware
        meshes.append({"material": mat, "renderer": "body" if mat == 0 else "bat", "positions": pos[:, :3].round(6).tolist(),
                       "normals": nrm.round(5).tolist(), "tangents": tangents.round(5).tolist(), "uvs": section["uvs"],
                       "bone_indices": bi, "bone_weights": bw, "triangles": section["triangles"]})

    def skin(section):
        bi, bw = [], []
        for infl in section["influences"]:
            top = sorted(infl, key=lambda x: -x[1])[:4]
            tot = sum(w for _, w in top) or 1.0
            ix = [b + 1 for b, _ in top] + [0] * (4 - len(top))
            ws = [w / tot for _, w in top] + [0.0] * (4 - len(top))
            bi.append(ix)
            bw.append([round(w, 5) for w in ws])
        return bi, bw

    for sec in body["sections"]:
        add(sec, 0, C, skin)
    # the nail bat: StaticMeshComponent on CharacterMesh0's RightHand (relative to the bone's world transform, scale kept)
    bat = json.loads((SRC / "bat.json").read_text())
    hand = next(i for i, b in enumerate(bones) if b["name"] == BAT["bone"])
    rel = yaw(BAT["yaw"]) @ np.diag([BAT["scale"]] * 3 + [1.0])
    rel[:3, 3] = BAT["t"]
    M_bat = C @ rest_w[hand] @ rel
    for sec in bat["sections"]:
        add(sec, 1, M_bat, lambda s: ([[hand + 1, 0, 0, 0]] * len(s["positions"]), [[1.0, 0.0, 0.0, 0.0]] * len(s["positions"])))

    def bone_point(name):
        i = names.index(name)
        return i, [round(float(c), 4) for c in rest_norm[i][:3, 3]]
    dummies, dummy_names = [], {}
    for did, name, bone in ((100, "Head", "Head"), (101, "Chest", "Spine2"), (102, "RightHand", "RightHand"), (103, "LeftHand", "LeftHand")):
        i, pnt = bone_point(bone)
        dummies.append({"id": did, "name": name, "bone": i, "position": pnt, "forward": [0.0, 0.0, -1.0], "up": [0.0, 1.0, 0.0]})
        dummy_names[name] = did
    height = max(max(p[1] for p in m["positions"]) for m in meshes)
    model = {"dst": DST, "nodes": nodes, "meshes": meshes, "materials": materials, "textures": textures, "dummies": dummies,
             "dummy_names": dummy_names, "model_scale": 1.0, "nr_scale": 1.0, "body_fx": [], "model_prefab": "BP_TUNG",
             "height_m": round(float(height), 3)}
    (OUT / "model.json").write_text(json.dumps(model))

    # ---- clips
    anims = {n: json.loads((SRC / f"anim_{n}.json").read_text()) for n, _ in BLEND}
    manifest, meta = [], {}

    def emit(aid, name, length, pose_at, loop, travel_mps=0.0, master=None, master_scale=1.0):
        n = max(2, int(round(length * FPS)) + 1)
        frames = []
        for f in range(n):
            local = pose_at(f / (n - 1) if loop or length > 0 else 0.0)
            w = worlds(bones, local)
            nr, _ = nr_locals(bones, w, (master(f, n) if master else np.eye(4)) @ C)
            if master_scale != 1.0:
                nr[0] = (nr[0][0], nr[0][1], (master_scale,) * 3)
            frames.append(nr)
        enc = encode_clip(frames, FPS, aid, DST)
        enc["source_entry"] = name
        (OUT / "clips" / f"{aid}.json").write_text(json.dumps(enc))
        manifest.append({"anim_id": aid, "duration": enc["duration"], "source_entry": name, "status": "ok"})
        meta[str(aid)] = {"name": name, "duration": enc["duration"], "loop": loop, "travel_mps": round(travel_mps, 4),
                          "travel_dir": [0.0, -1.0], "events": []}
        print(f"clip {aid} {name}: {enc['duration']:.3f} s{' loop' if loop else ''}{f' {travel_mps} m/s' if travel_mps else ''}", flush=True)

    idle = anims["Idle"]
    l_idle = (idle["frames"] - 1) / idle["fps"]
    emit(3000, "Idle", l_idle, lambda x: sample(idle, x * l_idle), True)
    l_roam, roam = blendspace(anims, ROAM_CMS)
    emit(3001, "Loco Roam", l_roam, roam, True, ROAM_CMS / 100.0)
    l_chase, chase = blendspace(anims, CHASE_CMS)
    emit(3002, "Loco Chase", l_chase, chase, True, CHASE_CMS / 100.0)

    def fall(f, n):  # Tung never dies in TUNG (he is replaced when hit); the native death role gets a fall from idle
        k = min(1.0, (f / max(1, n - 1)) ** 1.6)
        a = math.radians(90 * k)
        m = np.eye(4)
        m[:3, :3] = [[math.cos(a), -math.sin(a), 0], [math.sin(a), math.cos(a), 0], [0, 0, 1]]
        return m
    emit(3003, "Death", 1.2, lambda x: sample(idle, 0.0), False, master=fall)
    # BP_Player.jumpscare: the player's own copy of Tung ("tuffy", same mesh at scale 125 instead of 100) plays tuffy_Anim
    # once, facing the camera; the Master track carries that 1.25 scale
    tuffy = json.loads((SRC / "anim_tuffy.json").read_text())
    l_tuffy = (tuffy["frames"] - 1) / tuffy["fps"]
    emit(3004, "Jumpscare", l_tuffy, lambda x: sample(tuffy, min(x, 0.9999) * l_tuffy), False, master_scale=JUMPSCARE_SCALE)
    (OUT / "clips" / "manifest.json").write_text(json.dumps({"clips": manifest}, indent=1))
    (OUT / "clips.json").write_text(json.dumps(meta, indent=1))
    gameplay = {"capsule": {"radius": CAPSULE_RADIUS_CM / 100, "height": 2 * CAPSULE_HALF_HEIGHT_CM / 100},
                "speeds": {"roam": ROAM_CMS / 100, "chase": CHASE_CMS / 100}}
    (OUT / "gameplay.json").write_text(json.dumps(gameplay, indent=1))
    print(f"tung: {len(names)} bones, {len(meshes)} meshes, {len(meta)} clips, height {model['height_m']} m -> {OUT}")


if __name__ == "__main__":
    extract()
