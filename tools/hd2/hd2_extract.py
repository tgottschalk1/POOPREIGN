"""HELLDIVERS 2 character -> the shared intermediate files of the Unity-style imports (model.json, skeleton.json,
textures/*.dds, clips/<id>.json, clips.json), read with our own Stingray readers (hd2_archive, hd2_unit).

    tools/.venv/Scripts/python.exe tools/hd2/hd2_extract.py trooper            # data/hd2_roster.json key
    tools/.venv/Scripts/python.exe tools/hd2/hd2_extract.py trooper --list     # the unit's states / animations

- Space: Stingray is right-handed, Z up, characters face +Y; Nightreign models face -Z, Y up (the MHW / Valheim
  conversions: a reflection). Point p -> P p with P = [[-1,0,0],[0,0,1],[0,1,0]]... chosen by FACING below and checked
  on the Trooper (its gun arm / face point to -Z after conversion: extract --check).
- Skeleton: the unit's joints (bind matrices, unit space) -> local TRS under a prepended "Master" node.
- Meshes: the unit's geometry_group meshes of LOD0 (names without _LOD1.. / shadow / collision / gibs materials), each
  placed by its mesh node's matrix; skin through the mesh's skeleton map.
- Materials: LUT materials (id_masks_array + material_lut, the HD2 character shader) are baked to an albedo: per texel
  the material LUT row its ID masks select (filediver's lut.frag getMaterialLutRow), the row's base colour, shaded by
  base_data's AO; the normal map from base_data.xy. Plain materials use their albedo / normal textures.
- Clips: each animation of the unit's state machine sampled at 30 fps (keys: linear / slerp, from the initial state),
  root (StingrayEntityRoot) horizontal travel -> root motion, Hz.
"""
import argparse
import io
import json
import math
import re
from pathlib import Path
import shutil
import sys

import numpy as np

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(ROOT / "tools/ror2"))
sys.path.insert(0, str(ROOT / "tools/mhw"))
import hd2_archive as ar  # noqa: E402
import hd2_unit as hu  # noqa: E402

OUT = ROOT / "extracted/hd2"
FPS = 30.0
SKIP_MAT = ("damaged", "destroyed", "shadow", "collis", "gibs", "lod", "cull")


def roster():
    return json.loads((ROOT / "data/hd2_roster.json").read_text())


# ---------------------------------------------------------------- space
def p_matrix(facing):
    """Stingray -> Nightreign reflection. facing "+y": the character looks along Stingray +Y -> Nightreign -Z."""
    if facing == "+y":
        return np.array([[-1.0, 0, 0], [0, 0, 1.0], [0, -1.0, 0]])  # x -> -x, z -> y, y -> -z (det -1)
    return np.array([[1.0, 0, 0], [0, 0, 1.0], [0, 1.0, 0]])        # "-y": y -> z (det -1)


def conv_m4(m, P):
    P4 = np.eye(4)
    P4[:3, :3] = P
    return P4 @ m @ np.linalg.inv(P4)


def quat_of(r):
    """Rotation matrix (columns) -> quaternion (x, y, z, w)."""
    m = r
    tr = m[0, 0] + m[1, 1] + m[2, 2]
    if tr > 0:
        s = math.sqrt(tr + 1.0) * 2
        q = ((m[2, 1] - m[1, 2]) / s, (m[0, 2] - m[2, 0]) / s, (m[1, 0] - m[0, 1]) / s, 0.25 * s)
    elif m[0, 0] > m[1, 1] and m[0, 0] > m[2, 2]:
        s = math.sqrt(1.0 + m[0, 0] - m[1, 1] - m[2, 2]) * 2
        q = (0.25 * s, (m[0, 1] + m[1, 0]) / s, (m[0, 2] + m[2, 0]) / s, (m[2, 1] - m[1, 2]) / s)
    elif m[1, 1] > m[2, 2]:
        s = math.sqrt(1.0 + m[1, 1] - m[0, 0] - m[2, 2]) * 2
        q = ((m[0, 1] + m[1, 0]) / s, 0.25 * s, (m[1, 2] + m[2, 1]) / s, (m[0, 2] - m[2, 0]) / s)
    else:
        s = math.sqrt(1.0 + m[2, 2] - m[0, 0] - m[1, 1]) * 2
        q = ((m[0, 2] + m[2, 0]) / s, (m[1, 2] + m[2, 1]) / s, 0.25 * s, (m[1, 0] - m[0, 1]) / s)
    q = np.array(q)
    return q / (np.linalg.norm(q) or 1)


def rot_of(q):
    x, y, z, w = q
    return np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
                     [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
                     [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]])


def trs_of(m):
    t = m[:3, 3].copy()
    r = m[:3, :3]
    s = np.linalg.norm(r, axis=0)
    s[s < 1e-9] = 1
    return t, quat_of(r / s), s


def mat_of(t, q, s):
    m = np.eye(4)
    m[:3, :3] = rot_of(q) * np.asarray(s)
    m[:3, 3] = t
    return m


def _key(track, t):
    """Linear keyframes [[t, v...], ...] at time t (held past the ends)."""
    if not track:
        return None
    if t <= track[0][0]:
        return track[0][1:]
    for a, b in zip(track, track[1:]):
        if t <= b[0]:
            u = (t - a[0]) / max(1e-6, b[0] - a[0])
            return [va + (vb - va) * u for va, vb in zip(a[1:], b[1:])]
    return track[-1][1:]


def procedural(bones, frames, length, proc):
    """HD2 drives its vehicles in code (tank turrets, recoil, suspension): procedural motion on top of the clip's own
    frames (owner 2026-11-08: "all of the tanks still have no animations"). proc = {"length": s (the base frames loop /
    hold to it), "ops": [{"bone", "yaw": [[t, deg]...]} rotation about the model's vertical through the bone,
    {"bone", "pos": [[t, dx, dy, dz]...]} model-space offset (m), {"bone", "vibrate": [amp_m, hz]} vertical jitter,
    {"bone", "pitch": [[t, deg]...]} rotation about the model's right axis]}. Returns (frames, length)."""
    n_out = max(2, int(round(float(proc.get("length", length)) * FPS)) + 1)
    base = frames
    out = []
    names = {b["name"]: i for i, b in enumerate(bones)}
    for f in range(n_out):
        t = f / FPS
        pose = list(base[f % len(base)] if len(base) > 1 else base[0])
        # model-space rotation of each bone's parent in this pose
        world_r = []
        for b, (bt, bq, bs) in zip(bones, pose):
            r = rot_of(np.asarray(bq))
            world_r.append(world_r[b["parent"]] @ r if b["parent"] >= 0 else r)
        for op in proc.get("ops", []):
            i = names.get(op["bone"])
            if i is None:
                continue
            bt, bq, bs = pose[i]
            pr = world_r[bones[i]["parent"]] if bones[i]["parent"] >= 0 else np.eye(3)
            bt, bq = np.asarray(bt, dtype=float), np.asarray(bq, dtype=float)
            for kind, axis in (("yaw", (0.0, 1.0, 0.0)), ("pitch", (1.0, 0.0, 0.0))):
                v = _key(op.get(kind), t)
                if v is not None and abs(v[0]) > 1e-4:
                    ax = pr.T @ np.array(axis)  # the model axis in the parent's frame
                    ax = ax / (np.linalg.norm(ax) or 1)
                    h = math.radians(v[0]) / 2
                    qa = np.array([*(ax * math.sin(h)), math.cos(h)])
                    x1, y1, z1, w1 = qa
                    x2, y2, z2, w2 = bq
                    bq = np.array([w1 * x2 + x1 * w2 + y1 * z2 - z1 * y2, w1 * y2 - x1 * z2 + y1 * w2 + z1 * x2,
                                   w1 * z2 + x1 * y2 - y1 * x2 + z1 * w2, w1 * w2 - x1 * x2 - y1 * y2 - z1 * z2])
            v = _key(op.get("pos"), t)
            if v is not None:
                bt = bt + pr.T @ np.array(v)
            if op.get("vibrate"):
                amp, hz = op["vibrate"]
                bt = bt + pr.T @ np.array([0.0, amp * math.sin(2 * math.pi * hz * t) * (0.6 + 0.4 * math.sin(2 * math.pi * 1.7 * t)), 0.0])
            pose[i] = (tuple(float(c) for c in bt), tuple(float(c) for c in bq), bs)
        out.append(pose)
    return out, (n_out - 1) / FPS


def flight(bones, base, name, cfg):
    """Dropship / Gunship as troop carriers (invasions, 2026-12-23): the whole flight is baked into three clips over a body that
    never leaves the drop point - a character moved in the air warps through Havok, a capsule moved over real terrain catches on
    it. Roster "flight": {"height": hover (m), "from": [m behind, m above], "to": [m ahead, m above], "in_s", "hover_s", "out_s",
    "engines": bone regex, "cruise_deg": engine tilt in forward flight, "clamps": regex, "clamp_open_s": when they let go}.
    Clips: FlyIn, Hover, FlyOut; every other clip (Idle, Walk ...) parks the ship at the start of FlyIn, out of sight.
    Forward is model -Z: it comes from +Z, passes over the drop point and leaves over the player's head."""
    f = cfg["flight"]
    H, (back, above), (ahead, climb) = float(f["height"]), f["from"], f["to"]
    T = {"FlyIn": float(f["in_s"]), "Hover": float(f["hover_s"]), "FlyOut": float(f["out_s"])}
    L = T.get(name, 1.0)
    names = {b["name"]: i for i, b in enumerate(bones)}
    root = names[f.get("root", "StingrayEntityRoot")]
    engines = [i for i, b in enumerate(bones) if f.get("engines") and re.search(f["engines"], b["name"])]
    clamps = [i for i, b in enumerate(bones) if f.get("clamps") and re.search(f["clamps"], b["name"])]
    rest = [(tuple(b["t"][:3]), tuple(b["r"]), tuple(b["s"][:3])) for b in bones]
    smooth = lambda u: (lambda v: v * v * (3 - 2 * v))(min(1.0, max(0.0, u)))
    def axis_q(axis, deg):
        h = math.radians(deg) / 2
        return np.array([*(np.asarray(axis, dtype=float) * math.sin(h)), math.cos(h)])
    def mul(a, b):
        x1, y1, z1, w1 = a; x2, y2, z2, w2 = b
        return np.array([w1 * x2 + x1 * w2 + y1 * z2 - z1 * y2, w1 * y2 - x1 * z2 + y1 * w2 + z1 * x2,
                         w1 * z2 + x1 * y2 - y1 * x2 + z1 * w2, w1 * w2 - x1 * x2 - y1 * y2 - z1 * z2])
    n_out, out = max(2, int(round(L * FPS)) + 1), []
    for k in range(n_out):
        t = k / FPS
        u = t / L
        pose = list(base[k % len(base)])
        for i in engines + clamps:
            pose[i] = rest[i]
        if name == "FlyIn":     # fast and high, flares nose up, settles on the hover point
            z, y = back * (1 - u) ** 2.2, H + above * (1 - u) ** 2
            pitch, tilt, grip = -7.0 * (1 - smooth(u / .45)) + 11.0 * smooth((u - .35) / .25) * (1 - smooth((u - .72) / .28)), 1 - smooth((u - .3) / .5), 0.0
        elif name == "Hover":   # starts and ends on the hover pose
            z, y = 0.0, H + .3 * math.sin(2 * math.pi * u) * math.sin(math.pi * u)
            pitch, tilt, grip = 1.2 * math.sin(2 * math.pi * u), 0.0, smooth((t - float(f.get("clamp_open_s", .6))) / .35)
        elif name == "FlyOut":
            z, y = -ahead * u ** 2.2, H + climb * u ** 1.8
            pitch, tilt, grip = -9.0 * smooth(u / .3) + 14.0 * smooth((u - .45) / .4), smooth(u / .4), 1 - smooth(t / 1.0)
        else:                   # parked where FlyIn starts
            z, y, pitch, tilt, grip = back, H + above, -7.0, 1.0, 0.0
        # rotation of the parent chain down to the root bone is constant (converted axes): work in model space
        parent = np.eye(3)
        i = bones[root]["parent"]
        chain = []
        while i >= 0:
            chain.append(i); i = bones[i]["parent"]
        for i in reversed(chain):
            parent = parent @ rot_of(np.asarray(pose[i][1]))
        def turn(i, up, axis, deg):   # rotate bone i about a model axis; up = model rotation of its parent at rest
            bt, bq, bs = pose[i]
            ax = up.T @ np.asarray(axis, dtype=float)
            pose[i] = (bt, tuple(float(c) for c in mul(axis_q(ax / np.linalg.norm(ax), deg), np.asarray(bq, dtype=float))), bs)
        world = []                    # model rotations at rest (the root's own pitch comes on top through the hierarchy)
        for b, (bt, bq, bs) in zip(bones, pose):
            r = rot_of(np.asarray(bq))
            world.append(world[b["parent"]] @ r if b["parent"] >= 0 else r)
        for i in engines:
            turn(i, world[bones[i]["parent"]], (1, 0, 0), -float(f.get("cruise_deg", 55)) * tilt)
        for i in clamps:
            turn(i, world[bones[i]["parent"]], (0, 0, 1), float(f.get("clamp_deg", 28)) * grip * (1 if bones[i]["name"].startswith("l") else -1))
        turn(root, parent, (1, 0, 0), pitch)
        bt, bq, bs = pose[root]
        pose[root] = (tuple(float(c) for c in np.asarray(bt, dtype=float) + parent.T @ np.array([0.0, y, z])), bq, bs)
        out.append(pose)
    return out, (n_out - 1) / FPS


WHEEL_RE = re.compile(r"(roadwheel_\d+|backwheel|frontwheel|sprocket\w*|idler\w*)_rotation$")


GAIT_ARMS = {"r_front_tracks_arm": 0, "l_back_track_arm": 0, "l_front_tracks_arm": 1, "r_back_tracks_arm": 1}


def gait_ops(bones, base, spec, cfg, L):
    """Factory Strider (HD2 has only an idle for the siege engine; it walks on four track pods): a baked stepping gait,
    diagonal pod pairs half a cycle apart. A planted pod slides back in body space at the body's travel speed (no
    foot slide), then swings forward in a lifted arc. cfg.track_gait {stance 0.6, lift 1.0 m, turn_stride 1.2 m}.
    Cycle = the clip length (Walk 2.0 s / 4 m); touch-downs at phase 0 and 0.5 (the footstep sounds)."""
    g = cfg.get("track_gait") or {}
    stance = float(g.get("stance", 0.6))
    lift = float(g.get("lift", 1.0))
    trav = spec.get("travel_override")
    dist = abs(float(trav[1])) if trav else float(g.get("turn_stride", 1.2)) / max(stance, 0.2) / 1.0
    stride = dist * stance          # the slide while planted covers the body's travel in that time
    back = base == "WalkB"
    names = {b["name"] for b in bones}
    ops = []
    n = 40
    for arm, grp in GAIT_ARMS.items():
        if arm not in names:
            continue
        dirn = -1.0 if back else 1.0
        if base == "TurnL":      # turning left: the right side steps like a forward walk, the left side backwards
            dirn = 1.0 if arm.startswith("r_") else -1.0
        elif base == "TurnR":
            dirn = 1.0 if arm.startswith("l_") else -1.0
        keys = []
        for k in range(n + 1):
            t = L * k / n
            ph = ((t / L) - 0.5 * grp) % 1.0     # 0 = touch-down
            if ph < stance:
                z, y = stride * (ph / stance - 0.5), 0.0
            else:
                u = (ph - stance) / (1 - stance)
                z, y = stride * (0.5 - (0.5 - 0.5 * math.cos(math.pi * u))), lift * math.sin(math.pi * u)
            keys.append([t, 0.0, y, z * dirn])
        ops.append({"bone": arm, "pos": keys})
    return ops


def vehicle_ops(bones, name, spec, cfg, length):
    """Procedural ops every tracked vehicle gets on top of its roster "proc" (2026-12-14, owner 2026-12-13: Annihilator /
    Barrager / Shredder "no animations at all" - their moving clips were 6-12 mm of hull vibration, the meshes' 20
    roadwheels skinned to *_rotation bones stood still). Moving / turning clips spin every roadwheel about the axle
    (model X; forward rolling = negative, the wheel top moving to -Z) by whole turns per clip so the loop is seamless:
    distance per clip / wheel_radius (roster, default 0.35 m). Turns: one track forward, the other back. Roster
    "auto_wheels": false turns it off."""
    base = re.sub(r"(Recoil|Fast)$", "", name)
    L = float((spec.get("proc") or {}).get("length", length))
    ops = []
    if cfg.get("track_gait") and base in ("Walk", "WalkF", "WalkB", "Turn" + "L", "TurnR"):
        ops += gait_ops(bones, base, spec, cfg, L)
    if base in ("TurnL", "TurnR") and cfg.get("turret_track", True) and any(b["name"] == "attach_turret" for b in bones):
        # the turret leads the hull round: it snaps (0.2 s) to the target's side and the hull's turn catches up, so the
        # gun keeps pointing at the player (owner 2026-12-13: tank turrets do not track). Roster "turret_track_sign" flips it.
        rate = abs(float(spec.get("turn_deg_s") or cfg.get("turn_deg_s") or 35.0))
        a = min(70.0, rate * L) * (1.0 if base == "TurnR" else -1.0) * float(cfg.get("turret_track_sign", 1.0))
        ops.append({"bone": "attach_turret", "yaw": [[0.0, 0.0], [min(0.25, L / 4), a], [L, 0.0]]})
    if cfg.get("auto_wheels") is False:
        return ops
    wheels = [b["name"] for b in bones if WHEEL_RE.search(b["name"])]
    if not wheels or base not in ("Walk", "WalkF", "WalkB", "Run", "TurnL", "TurnR"):
        return ops
    trav = spec.get("travel_override")
    dist = math.hypot(*trav[:2]) if trav else 2.0 * L
    if base.startswith("Turn"):
        dist = max(dist, 1.5 * L)  # turning in place: the tracks still run
    r = float(cfg.get("wheel_radius", 0.35))
    deg = 360.0 * max(1, round(dist / (2 * math.pi * r)))
    for w in wheels:
        left = w.startswith("l_")
        sgn = -1.0
        if base == "WalkB":
            sgn = 1.0
        elif base == "TurnL":  # turning left: the left track runs back, the right one forward
            sgn = 1.0 if left else -1.0
        elif base == "TurnR":
            sgn = -1.0 if left else 1.0
        ops.append({"bone": w, "pitch": [[0.0, 0.0], [L, sgn * deg]]})
    return ops


# ---------------------------------------------------------------- unit
class Character:
    def __init__(self, key, cfg, dd=None):
        self.key, self.cfg = key, cfg
        self.dd = dd or ar.DataDir()
        self.names = ar.known_names()
        self.thin = {h >> 32: n for h, n in self.names.items()}
        tp = ar.THIRD / "hashes" / "thinhashes.txt"
        if tp.exists():
            for line in tp.read_text(encoding="utf-8", errors="replace").splitlines():
                line = line.strip()
                if line:
                    self.thin.setdefault(ar.murmur64a(line) >> 32, line)
        self.unit_path = cfg["unit"]
        self.unit = hu.read_unit(self.dd.read(self.unit_path, "unit"))
        self.bone_hashes, bone_names = hu.read_bones(self.dd.read(self.unit["bones"], "bones"))
        self.thin.update(zip(self.bone_hashes, bone_names))
        self.P = p_matrix(cfg.get("facing", "+y"))
        joints = self.unit["joints"]
        for j in joints:
            j.name = self.thin.get(j.name_hash, f"j{j.name_hash:08x}")
        self.joint_by_hash = {j.name_hash: j.index for j in joints}

    def name(self, h):
        return self.names.get(h, f"{h:016x}")

    # skeleton: Master + every joint (local TRS in Nightreign space)
    def skeleton(self):
        joints = self.unit["joints"]
        world = [conv_m4(j.matrix, self.P) for j in joints]
        bones = [{"name": "Master", "path": "Master", "lock_translation": False, "parent": -1,
                  "t": [0.0, 0.0, 0.0, 0.0], "r": [0.0, 0.0, 0.0, 1.0], "s": [1.0, 1.0, 1.0, 0.0]}]
        self.bind_local = []
        for j, w in zip(joints, world):
            parent = j.parent if j.parent != j.index else -1
            local = w if parent < 0 else np.linalg.inv(world[parent]) @ w
            t, q, s = trs_of(local)
            self.bind_local.append((t, q, s))
            bones.append({"name": j.name, "path": j.name, "lock_translation": False, "parent": parent + 1,
                          "t": [*map(float, t), 0.0], "r": list(map(float, q)), "s": [*map(float, s), 0.0]})
        self.world_bind = world
        return bones

    # meshes of LOD0 (the character's, or an attached unit's: a weapon placed at one of the character's joints)
    def pose_skin(self, u, anim, t=0.0):
        """Skin matrices (Stingray space, per joint) posing unit `u` with one frame of animation `anim`."""
        cache = self.__dict__.setdefault("_pose_cache", {})  # parsed bones / animations (posed many times per build)
        if ("b", u["bones"]) not in cache:
            cache[("b", u["bones"])] = hu.read_bones(self.dd.read(u["bones"], "bones"))
        if ("a", anim) not in cache:
            cache[("a", anim)] = hu.read_animation(self.dd.read(anim, "animation"))
        bh, _ = cache[("b", u["bones"])]
        a = cache[("a", anim)]
        track = {}
        for i in range(a["bones"]):
            j = next((x.index for x in u["joints"] if i < len(bh) and x.name_hash == bh[i]), None)
            if j is not None:
                track[j] = i
        joints = u["joints"]
        world = {}

        def posed(j):
            if j.index in world:
                return world[j.index]
            parent = joints[j.parent] if j.parent != j.index else None
            ti = track.get(j.index)
            if ti is not None and not a["initial"][ti][3]:
                keys = a["keys"].get(ti, {})
                init = a["initial"][ti]
                local = mat_of(hu.sample_track(keys.get("p"), t, init[0]), hu.sample_track(keys.get("r"), t, init[1], rot=True),
                               hu.sample_track(keys.get("s"), t, init[2]))
            else:
                local = j.matrix if parent is None else np.linalg.inv(parent.matrix) @ j.matrix
            world[j.index] = local if parent is None else posed(parent) @ local
            return world[j.index]
        return [posed(j) @ np.linalg.inv(j.matrix) for j in joints]

    def meshes(self, unit_path=None, attach=None, pose=None, offset=None):
        unit_path = unit_path or self.unit_path
        # a unit known only by its hash ("0x..." - the Bruiser's rocket pod has no name in the known-name list)
        ukey = int(unit_path, 16) if isinstance(unit_path, str) and unit_path.startswith("0x") else unit_path
        u = self.unit if unit_path == self.unit_path else hu.read_unit(self.dd.read(ukey, "unit"))
        if u is not self.unit and u["bones"]:
            try:
                bh, bn = hu.read_bones(self.dd.read(u["bones"], "bones"))
                self.thin.update(zip(bh, bn))
            except KeyError:
                pass
        for j in u["joints"]:
            j.name = self.thin.get(j.name_hash, f"j{j.name_hash:08x}")
        skin = self.pose_skin(u, int(pose, 16) if str(pose).startswith("0x") else ar.murmur64a(pose)) if pose else None
        W = np.eye(4)
        attach_idx = None
        if attach is not None:
            attach_idx = next(j.index for j in self.unit["joints"] if j.name == attach)
            W = self.unit["joints"][attach_idx].matrix
        if u["geometry_group"]:
            gg = self.dd.read(u["geometry_group"], "geometry_group")
            infos, layouts = hu.read_geometry_group(gg)
            heads = infos.get(ukey if isinstance(ukey, int) else ar.murmur64a(unit_path), [])
            gpu = self.dd.read(u["geometry_group"], "geometry_group", ar.GPU)
        else:
            heads, layouts = u["meshes"], u["layouts"]
            gpu = self.dd.read(ukey, "unit", ar.GPU)
        joints = u["joints"]
        game_mesh = next((j.index for j in joints if j.name == "game_mesh"), None)
        by_unit_name = {m.name_hash: m for m in u["meshes"]}
        out = []
        # LOD0: of the meshes under one parent node (the LOD group), the one with the most triangles (names are often
        # unknown hashes, so "_LOD1" cannot be relied on)
        def node_of(m):
            n = next((j.index for j in joints if j.name_hash == m.name_hash), None)
            um_ = by_unit_name.get(m.name_hash)
            return um_.transform_idx if n is None and um_ is not None else n
        best = {}
        for m in heads:
            n = node_of(m)
            parent = joints[n].parent if n is not None and n < len(joints) else None
            tris = sum(g[4] for g in m.groups)
            if parent not in best or tris > best[parent][0]:
                best[parent] = (tris, m)
        lod0 = {id(v[1]) for v in best.values()}
        # the lowest LOD level present per mesh base name ("g_body" = 0, "g_body_LOD2" = 2)
        def lod_of(m):
            nm = self.thin.get(m.name_hash, f"{m.name_hash:08x}").lower()
            r = re.search(r"_lod(\d)$", nm)
            return (nm[:r.start()] if r else nm), (int(r.group(1)) if r else 0)
        lowest = {}
        for m in heads:
            b_, l_ = lod_of(m)
            lowest[b_] = min(lowest.get(b_, 9), l_)
        for m in heads:
            if id(m) not in lod0:
                continue
            mname = self.thin.get(m.name_hash, f"{m.name_hash:08x}")
            low = mname.lower()
            b_, l_ = lod_of(m)
            if l_ > lowest[b_]:  # a coarser LOD of a mesh present in more detail
                continue
            # no "_LODn" name test: the group's most detailed mesh is LOD0 by construction, and some units ship no LOD0
            # (cha_conscript_tier_2, the Shotgun Trooper: g_body_LOD1..4 - the test dropped its whole body, in game the
            # owner saw only the gun's red dot, 2026-11-08)
            if "shadow" in low or "collision" in low or low.endswith("_cull"):
                continue
            # node matrix: the joint under game_mesh named like the mesh, else the unit mesh's transform index
            node = next((j.index for j in joints if j.name_hash == m.name_hash and (game_mesh is None or j.parent == game_mesh)), None)
            um = by_unit_name.get(m.name_hash)
            if node is None and um is not None and um.transform_idx >= 0:
                node = um.transform_idx
            if node is None:
                node = next((j.index for j in joints if j.name_hash == m.name_hash), None)
            M = W @ (joints[node].matrix if node is not None else np.eye(4))
            smap = u["skeleton_maps"][um.skeleton_map] if um is not None and 0 <= um.skeleton_map < len(u["skeleton_maps"]) else None
            layout = layouts[m.layout]
            for gi, g in enumerate(m.groups):
                mat_idx, v_off, n_v, i_off, n_i, _ = g
                mat_hash = m.materials[mat_idx] if mat_idx < len(m.materials) else None
                mat_name = self.thin.get(mat_hash, f"{mat_hash:08x}") if mat_hash is not None else "unknown"
                mat_file = self.names.get(u["materials"].get(mat_hash, 0), "")
                if any(k in mat_name.lower() for k in SKIP_MAT) or any(k in mat_file for k in ("placeholder", "shadow")):
                    continue
                v = hu.read_vertices(gpu, layout, v_off, n_v)
                idx = hu.read_indices(gpu, layout, i_off, n_i).reshape(-1, 3)
                pos = np.array(v["positions"], float)
                if skin is not None:  # posed attachment: skin in the attached unit's own space, then place on the joint
                    own = np.array(v["bone_ids"] or [[0, 0, 0, 0]] * n_v, int)
                    if smap is not None and gi < len(smap["remap"]):
                        remap_, bidx_ = smap["remap"][gi], smap["bone_indices"]
                        own = np.vectorize(lambda k: bidx_[remap_[k]] if k < len(remap_) else 0)(own)
                    ow = np.array(v["weights"] or [[1, 0, 0, 0]] * n_v, float)
                    ow /= np.maximum(ow.sum(1, keepdims=True), 1e-9)
                    Mn = np.linalg.inv(W) @ M
                    pm = np.c_[pos, np.ones(len(pos))] @ Mn.T
                    S = np.stack(skin)
                    posed_ = np.zeros_like(pm)
                    nm = np.array(v["normals"], float) @ (Mn[:3, :3] / np.maximum(np.linalg.norm(Mn[:3, :3], axis=0), 1e-9)).T
                    posed_n = np.zeros_like(nm)
                    for k in range(4):
                        Sk = S[np.clip(own[:, k], 0, len(skin) - 1)]
                        posed_ += ow[:, k:k + 1] * np.einsum("nij,nj->ni", Sk, pm)
                        posed_n += ow[:, k:k + 1] * np.einsum("nij,nj->ni", Sk[:, :3, :3], nm)
                    if offset:  # the posed unit moved as a whole (its own model space, Stingray: z up)
                        posed_[:, :3] += np.asarray(offset, float)
                    pos = (posed_ @ W.T)[:, :3] @ self.P.T
                    Rw = W[:3, :3] / np.maximum(np.linalg.norm(W[:3, :3], axis=0), 1e-9)
                    nrm = posed_n @ Rw.T @ self.P.T
                    R = Rw
                else:
                    pos = (np.c_[pos, np.ones(len(pos))] @ M.T)[:, :3] @ self.P.T
                    R = M[:3, :3] / np.maximum(np.linalg.norm(M[:3, :3], axis=0), 1e-9)
                    nrm = np.array(v["normals"], float) @ R.T @ self.P.T
                nrm /= np.maximum(np.linalg.norm(nrm, axis=1, keepdims=True), 1e-9)
                tans = []
                for t in v["tangents"]:
                    if t is None:
                        tans.append([1.0, 0.0, 0.0, 1.0])
                    else:
                        d = np.asarray(t[:3]) @ R.T @ self.P.T
                        d /= np.linalg.norm(d) or 1
                        tans.append([*d, -float(t[3])])  # reflection flips the bitangent sign
                ids = np.array(v["bone_ids"] or [[0, 0, 0, 0]] * n_v, int)
                w = np.array(v["weights"] or [[1, 0, 0, 0]] * n_v, float)
                if attach_idx is not None:  # rigid on the character's attach joint
                    ids = np.zeros((n_v, 4), int)
                    ids[:, 0] = attach_idx
                    w = np.array([[1.0, 0, 0, 0]] * n_v)
                elif smap is not None and gi < len(smap["remap"]):
                    remap, bidx = smap["remap"][gi], smap["bone_indices"]
                    ids = np.vectorize(lambda k: bidx[remap[k]] if k < len(remap) else 0)(ids)
                elif node is not None:
                    ids[:] = node
                    w = np.array([[1.0, 0, 0, 0]] * n_v)
                w /= np.maximum(w.sum(1, keepdims=True), 1e-9)
                tri = idx - v_off if idx.min() >= v_off else idx
                if np.linalg.det(M[:3, :3]) < 0:
                    tri = tri[:, [0, 2, 1]]
                # keep only the vertices this group's triangles use (groups share one vertex range)
                used = np.unique(tri)
                remap_v = np.full(len(pos), -1, int)
                remap_v[used] = np.arange(len(used))
                pos, nrm, tans_a = pos[used], nrm[used], np.array(tans)[used]
                uvs_a = np.array(v["uvs"] or [[0, 0]] * n_v, float)[used]
                ids, w = ids[used], w[used]
                tri = remap_v[tri]
                out.append({"name": mname, "group": gi, "material": mat_name, "material_hash": mat_hash,
                            "material_file": u["materials"].get(mat_hash),
                            "positions": pos, "normals": nrm, "tangents": tans_a,
                            "uvs": uvs_a, "bone_ids": ids + 1, "weights": w,
                            "triangles": tri[:, [0, 2, 1]]})  # the space reflection flips the winding
        return out

    # animations of the state machine
    def states(self):
        if not self.unit["state_machine"]:
            return None
        return hu.read_state_machine(self.dd.read(self.unit["state_machine"], "state_machine"))

    def animation_hashes(self):
        sm = self.states()
        seen = []
        for layer in (sm or {}).get("layers", []):
            for s in layer["states"]:
                for a in s["animations"]:
                    if a not in seen:
                        seen.append(a)
        return seen

    def sample(self, anim_hash):
        """Animation -> frames [[(t, q, s) per skeleton bone incl. Master]], root travel samples, duration."""
        a = hu.read_animation(self.dd.read(anim_hash, "animation"))
        track_joint = {}
        for i in range(a["bones"]):
            if i < len(self.bone_hashes):
                j = self.joint_by_hash.get(self.bone_hashes[i])
                if j is not None:
                    track_joint[j] = i
        n = max(2, int(round(a["length"] * FPS)) + 1)
        joints = self.unit["joints"]
        root = next((j.index for j in joints if j.parent == j.index), 0)
        frames, travel = [], []
        start = None
        for f in range(n):
            t = min(a["length"], f / FPS)
            locals_ = []
            for j in joints:
                ti = track_joint.get(j.index)
                if ti is None:
                    locals_.append(None)
                    continue
                init = a["initial"][ti]
                if init[3]:  # additive layer (recoil): not a full pose
                    locals_.append(None)
                    continue
                keys = a["keys"].get(ti, {})
                pos = hu.sample_track(keys.get("p"), t, init[0])
                rot = hu.sample_track(keys.get("r"), t, init[1], rot=True)
                scl = hu.sample_track(keys.get("s"), t, init[2])
                locals_.append(conv_m4(mat_of(pos, rot, scl), self.P))
            pose = [((0.0, 0.0, 0.0), (0.0, 0.0, 0.0, 1.0), (1.0, 1.0, 1.0))]
            for j, (bt, bq, bs), m in zip(joints, self.bind_local, locals_):
                if m is None:
                    pose.append((tuple(bt), tuple(bq), tuple(bs)))
                    continue
                tt, qq, ss = trs_of(m)
                if j.index == root:
                    if start is None:
                        start = tt.copy()
                    travel.append([float(tt[0] - start[0]), 0.0, float(tt[2] - start[2]), 0.0])
                    tt = np.array([start[0], tt[1], start[2]])  # the travel goes to the root motion, height stays
                pose.append((tuple(map(float, tt)), tuple(map(float, qq)), tuple(map(float, ss))))
            frames.append(pose)
        additive = any(init[3] for init in a["initial"])
        return frames, travel, a["length"], a["beats"], additive


# ---------------------------------------------------------------- textures
def dds_image(data):
    from PIL import Image
    return Image.open(io.BytesIO(data))


# DXGI formats: bytes per pixel (uncompressed) or per 4x4 block (BC), numpy dtype + channels for uncompressed ones
UNCOMP = {2: ("<f4", 4), 10: ("<f2", 4), 11: ("<u2", 4), 24: ("<u4", 1), 28: ("u1", 4), 29: ("u1", 4), 41: ("<f4", 1),
          49: ("u1", 2), 54: ("<f2", 1), 61: ("u1", 1), 87: ("u1", 4), 88: ("u1", 4), 91: ("u1", 4)}
BLOCK = {70: 8, 71: 8, 72: 8, 73: 16, 74: 16, 75: 16, 76: 16, 77: 16, 78: 16, 79: 8, 80: 8, 81: 8, 82: 16, 83: 16, 84: 16,
         94: 16, 95: 16, 96: 16, 97: 16, 98: 16, 99: 16}


def dds_arrays(data):
    """A DDS (texture array or not) -> list of float arrays (H, W, 4) per layer, mip 0 only. Uncompressed formats are
    decoded here (float LUTs keep their values), block-compressed ones through Pillow."""
    import struct
    from PIL import Image
    h, w = struct.unpack_from("<II", data, 12)
    mips = max(1, struct.unpack_from("<I", data, 28)[0])
    fourcc = data[84:88]
    head, array, fmt = 128, 1, None
    if fourcc == b"DX10":
        fmt, _, _, array, _ = struct.unpack_from("<IIIII", data, 128)
        head = 148
    else:
        fmt = {b"DXT1": 71, b"DXT3": 74, b"DXT5": 77, b"ATI2": 83, b"BC5U": 83, b"ATI1": 80}.get(fourcc, 71)
    def level_size(k):
        mw, mh = max(1, w >> k), max(1, h >> k)
        if fmt in UNCOMP:
            dt, ch = UNCOMP[fmt]
            return mw * mh * ch * np.dtype(dt).itemsize
        return max(1, (mw + 3) // 4) * max(1, (mh + 3) // 4) * BLOCK.get(fmt, 16)
    layer = sum(level_size(k) for k in range(mips))
    out = []
    for i in range(max(1, array)):
        o = head + i * layer
        if fmt in UNCOMP:
            dt, ch = UNCOMP[fmt]
            a = np.frombuffer(data, dt, w * h * ch, o).reshape(h, w, ch).astype(np.float64)
            if dt == "u1":
                a = a / 255.0
            if fmt in (87, 88, 91):  # BGRA
                a = a[:, :, [2, 1, 0, 3]]
            if ch < 4:
                a = np.dstack([a] + [np.zeros((h, w))] * (3 - ch) + [np.ones((h, w))]) if ch < 3 else np.dstack([a, np.ones((h, w))])
            out.append(a)
        else:
            one = bytearray(data[:head]) + data[o:o + layer]
            if fourcc == b"DX10":
                struct.pack_into("<I", one, 128 + 12, 1)
            img = Image.open(io.BytesIO(bytes(one)))
            img.load()
            out.append(np.asarray(img.convert("RGBA"), np.float64) / 255.0)
    return out


def dds_layers(data):
    from PIL import Image
    return [Image.fromarray((np.clip(a, 0, 1) * 255).astype(np.uint8)) for a in dds_arrays(data)]


_TILER = None
TILER = "content/art_shared/textures/customization/material_library/detail_tilers/customization_detail_tiler_array"


def detail_tiler(dd):
    """HD2's global material detail tiler array (lut.frag customization_material_detail_tiler_array, bound by
    filediver from this path): 26 layers of micro detail whose zw drive the wear / intensity terms."""
    global _TILER
    if _TILER is None:
        _TILER = dds_arrays(hu.read_texture(dd, TILER))
    return _TILER


METALLIC_MAP = True  # extract() sets it from the roster's "metallic_map" (default on)


def lut_colour(lut, row, base, h, w, dd=None, samples=24):
    """HD2's character shader colour path (filediver lut.frag main(), read 2026-11-07), per texel: the base colour is
    mixed toward the detail colour (lut_2) by the detail intensity, then toward the worn colour (lut_6) and the
    edge colour (lut_5) by the detail roughness - driven by base_data's wear (w) and occlusion (z) and by the
    material detail tiler (the row's layer, sampled through UV1 in the game). The tiler's coefficients are large
    (x -15 .. x 26) and its layers are not zero-mean, so the bake averages the shader's output over `samples` real
    texels of each row's tiler layer (the expected colour at viewing distance). This paints the bots' worn red plates
    with bare-metal edges, dark gunmetal hulls with rusted / bright worn edges. Not baked: camo (bots' camo controls
    are -1), pattern / decals / weathering (none on the bot materials). The old bake used only the base colour.
    Returns (sRGB colour h x w x 3, metallic h x w, roughness h x w)."""
    L = lambda c: lut[row, c]
    if base is not None:
        b = base if base.shape[:2] == (h, w) else np.asarray(
            __import__("PIL.Image", fromlist=["Image"]).fromarray((base * 255).astype(np.uint8)).resize((w, h)), float) / 255.0
        bw, bz = b[:, :, 3], b[:, :, 2]
    else:
        bw, bz = np.full((h, w), 0.5), np.full((h, w), 1.0)
    base_c, det, l2, l3, l4, l5, l6, mdc = L(0), L(1), L(2), L(3), L(4), L(5), L(6), L(7)
    wear = bw - 0.5
    ao = 1 - (bz * 0.4 + 0.6)

    def boosted(v):  # lut_N + (lut_N.xy * max((roughness - 0.5) * lut_N.z, 0) * 4, 0, 0)
        k = np.maximum(wear * v[..., 2], 0) * 4
        out = v.copy()
        out[..., 0] += v[..., 0] * k
        out[..., 1] += v[..., 1] * k
        return out
    b4, b3, bm = boosted(l4), boosted(l3), boosted(mdc)
    # per LUT row: `samples` tiler texels (zw - 0.5) of its detail layer (detail_layer.x); none = the old zero mean
    nrows = lut.shape[0]
    tz = np.zeros((nrows, samples, 2))
    if dd is not None:
        try:
            tiler = detail_tiler(dd)
            rng = np.random.default_rng(1234)
            for r in range(nrows):
                if lut[r, 0, 3] <= 3.0:  # lut.frag: the tiler is used for base_color.w <= 3
                    layer = tiler[int(lut[r, 1, 0]) % len(tiler)]
                    ys, xs = rng.integers(0, layer.shape[0], samples), rng.integers(0, layer.shape[1], samples)
                    tz[r] = layer[ys, xs][:, 2:4] - 0.5
        except Exception as error:  # the tiler is optional: fall back to its zero mean
            print(f"  detail tiler unavailable ({error}); zero-mean bake", flush=True)
    acc_c = np.zeros((h, w, 3)); acc_m = np.zeros((h, w)); acc_r = np.zeros((h, w)); acc_i = np.zeros((h, w))
    for k in range(samples):
        mx, my = tz[row, k, 0], tz[row, k, 1]
        md = np.stack([mx, my, wear, -0.4 * bz + 0.4], -1)   # material_detailing_xy
        detail_rough = np.clip((b4 * md).sum(-1) + det[..., 3], 0, 1)
        t = np.clip(my + 0.5, 0, 1)
        mod = md.copy()
        mod[..., 3] = ao * (ao * (1 - t) + t)
        detail_int = np.clip((b3 * mod).sum(-1) + det[..., 2], 0, 1)
        acc_m += np.clip(l6[..., 3] + (bm * md).sum(-1), 0, 1)
        c = base_c[..., :3] + detail_int[..., None] * (l2[..., :3] - base_c[..., :3])
        c = c + detail_rough[..., None] * (l6[..., :3] - c)
        c = c + (detail_rough * detail_rough)[..., None] * (l5[..., :3] - c)
        acc_c += c
        acc_i += detail_int
    c, metal, detail_int = acc_c / samples, acc_m / samples, acc_i / samples
    # Nightreign's C[AMSN] templates get no metallic map from the importer: bare metal keeps most of its brightness
    # (HD2's chrome skulls / worn edges read silver) but loses a little so it does not look like white paint
    if not METALLIC_MAP:
        c = c * (1 - 0.2 * metal)[..., None]
    # roughness: the row's (lut_10.x), pulled toward the detail roughness target (detail_tiling.y) by the detail intensity
    tiling = L(22)
    rough = L(10)[..., 0]
    rough = np.clip(tiling[..., 2] * detail_int * (tiling[..., 1] - rough) + rough, 0, 1)
    return np.clip(c, 0, 1), metal, rough


def bake_lut(dd, mat, thin, out_dir, stem, size=2048):
    """LUT material -> (albedo RGB, normal RGB) PIL images, following lut.frag's base colour path."""
    from PIL import Image
    tex = {thin.get(k, f"{k:08x}"): v for k, v in mat["textures"].items()}
    ids = dds_arrays(hu.read_texture(dd, tex["id_masks_array"]))
    lut = dds_arrays(hu.read_texture(dd, tex["material_lut"]))[0]
    base = dds_arrays(hu.read_texture(dd, tex["base_data"]))[0] if "base_data" in tex else None
    h, w = ids[0].shape[:2]
    if base is not None and base.shape[0] > h:  # bake at the base_data resolution (masks sampled nearest)
        k = base.shape[0] // h
        ids = [np.repeat(np.repeat(a, k, 0), k, 1) for a in ids]
        h, w = ids[0].shape[:2]
    # lut.frag getMaterialLutRow: per mask layer the FIRST channel >= 0.496 picks the row; a later layer overrides
    # (the old bake let the last channel of a layer win: wrong rows wherever two channels overlap)
    row = np.zeros((h, w), int)
    for li, a in enumerate(ids):
        for ch in range(3, -1, -1):  # reversed so the first matching channel is the one written last
            hit = a[:, :, ch] >= 0.496
            row[hit] = li * 4 + ch
    row = np.clip(row, 0, lut.shape[0] - 1)
    color, metal, rough = lut_colour(lut, row, base, h, w, dd)
    # emissive: pure-colour rows whose LUT roughness column is over 1 (the bots' red lights)
    glow = (lut[row, 10, 0] > 1.0) & (lut[row, 0, :3].max(-1) > 0.9)
    emissive = np.where(glow[:, :, None], lut[row, 0, :3], 0.0)
    if base is not None:
        from PIL import Image as _I
        b = base if base.shape[:2] == (h, w) else np.asarray(_I.fromarray((base * 255).astype(np.uint8)).resize((w, h)), float) / 255.0
        ao = b[:, :, 2] * 0.4 + 0.6
        color = color * ao[:, :, None]
        nx, ny = b[:, :, 0] * 2 - 1, b[:, :, 1] * 2 - 1
        nz = np.sqrt(np.clip(1 - nx * nx - ny * ny, 0, 1))
        normal = Image.fromarray((np.dstack([nx, ny, nz]) * 127.5 + 127.5).clip(0, 255).astype(np.uint8))
    else:
        normal = Image.new("RGB", (w, h), (128, 128, 255))
    albedo = Image.fromarray((color.clip(0, 1) * 255).astype(np.uint8))
    em = Image.fromarray((emissive.clip(0, 1) * 255).astype(np.uint8)) if glow.any() else None
    metal_img = Image.fromarray((np.clip(metal, 0, 1) * 255).astype(np.uint8)).convert("RGB") if METALLIC_MAP and metal.max() > 0.05 else None
    return albedo, normal, em, metal_img


def material_textures(char, mat_hash, out_dir, dst, mat_file=None):
    """(albedo name, normal name, emissive name, textures, info) written as DDS into out_dir/textures."""
    import mhw_extract
    from PIL import Image
    dd, thin = char.dd, char.thin
    mat_file = mat_file or char.unit["materials"].get(mat_hash)
    if mat_file is None:
        return None
    mat = hu.read_material(dd.read(mat_file, "material"))
    usage = {thin.get(k, f"{k:08x}"): v for k, v in mat["textures"].items()}
    stem = f"{dst}_{len(list((out_dir / 'textures').glob('*_a.dds'))):02d}"
    if "id_masks_array" in usage and "material_lut" in usage:
        albedo, normal, emissive, metal_img = bake_lut(dd, mat, thin, out_dir, stem)
    else:
        pick = lambda *names: next((usage[n] for n in names if n in usage), None)
        a = pick("albedo", "base_color", "color", "albedo_iridescence", "base_color_metal_map")
        nrm = pick("normal", "normal_map", "nar", "normal_xy_ao_rough_map", "base_data")
        emissive, metal_img = None, None
        albedo = dds_layers(hu.read_texture(dd, a))[0].convert("RGB") if a else Image.new("RGB", (64, 64), (128, 128, 128))
        normal = dds_layers(hu.read_texture(dd, nrm))[0].convert("RGB") if nrm else Image.new("RGB", (64, 64), (128, 128, 255))
    for img_, suffix, role in ((albedo, "a", "a"), (normal, "n", "n")):
        if max(img_.size) > 2048:
            k = 2048 / max(img_.size)
            img_ = img_.resize((int(img_.size[0] * k), int(img_.size[1] * k)), Image.LANCZOS)
        if suffix == "a":
            albedo = img_
        else:
            normal = img_
    tex = {}
    tex[f"{stem}_a"] = mhw_extract.write_dds(albedo, out_dir / "textures" / f"{stem}_a.dds", "a")
    tex[f"{stem}_n"] = mhw_extract.write_dds(normal, out_dir / "textures" / f"{stem}_n.dds", "n")
    em_name = None
    if emissive is not None:
        em_name = f"{stem}_e"
        tex[em_name] = mhw_extract.write_dds(emissive, out_dir / "textures" / f"{em_name}.dds", "a")
    m_name = None
    if metal_img is not None:  # HD2's metallic (lut_6.w + detail) -> Nightreign's single-channel _m (BC4)
        m_name = f"{stem}_m"
        tex[m_name] = mhw_extract.write_dds(metal_img.resize(albedo.size), out_dir / "textures" / f"{m_name}.dds", "m")
    return f"{stem}_a", f"{stem}_n", em_name, tex, {"material": char.name(mat_file), "usages": sorted(usage), "metallic": m_name}


# ---------------------------------------------------------------- extract
def extract(key, check=False):
    cfg = roster()["units"][key]
    dst = cfg["dst"]
    char = Character(key, cfg)
    out = OUT / key
    if out.exists():
        shutil.rmtree(out)
    (out / "textures").mkdir(parents=True)
    (out / "clips").mkdir()
    global METALLIC_MAP
    METALLIC_MAP = bool(cfg.get("metallic_map", True))
    bones = char.skeleton()
    (out / "skeleton.json").write_text(json.dumps({"bones": bones, "model_scale": 1.0,
                                                   "source": f"HELLDIVERS 2 {cfg['unit']}"}, indent=1))
    nodes = [{"name": b["name"], "parent": b["parent"], "t": b["t"][:3], "q": b["r"], "s": b["s"][:3]} for b in bones]
    meshes = char.meshes()
    for att in cfg.get("attachments", []):  # held weapons: rigid on their attach joint
        meshes += char.meshes(att["unit"], att["joint"], att.get("pose"), att.get("offset"))
    materials, textures, out_meshes, mat_index, mat_report = [], {}, [], {}, {}
    for m in meshes:
        if m["material_hash"] not in mat_index:
            res = material_textures(char, m["material_hash"], out, dst, m.get("material_file"))
            if res is None:
                print(f"WARNING {key}: mesh {m['name']} material {m['material']} has no material file")
                continue
            alb, nrm, emi, tex, info = res
            textures.update(tex)
            mat_report[m["material"]] = info
            mat_index[m["material_hash"]] = len(materials)
            materials.append({"name": f"{dst}_{m['material']}", "albedo": alb, "normal": nrm, "emissive": emi,
                              "cull": 2, "alpha_cutoff": None, **({"metallic": info["metallic"]} if info.get("metallic") else {})})
        bi = m["bone_ids"]
        out_meshes.append({"material": mat_index[m["material_hash"]], "renderer": f"{m['name']}_{m['group']}",
                           "positions": m["positions"].round(6).tolist(), "normals": m["normals"].round(5).tolist(),
                           "tangents": m["tangents"].round(5).tolist(), "uvs": m["uvs"].round(6).tolist(),
                           "bone_indices": bi.tolist(), "bone_weights": m["weights"].round(5).tolist(),
                           "triangles": m["triangles"].tolist()})
    if not out_meshes:
        raise RuntimeError(f"{key}: no LOD0 meshes")
    allp = np.concatenate([np.array(x["positions"]) for x in out_meshes])
    # dummies: head / chest / hands by joint name
    want = {"Head": ("head",), "Chest": ("spine3", "spine_3", "chest", "spine2", "spine_2", "spine"),
            "RightHand": ("hand_r", "r_hand", "right_hand", "hand_right"), "LeftHand": ("hand_l", "l_hand", "left_hand", "hand_left")}
    dummies, dnames = [], {}
    for k, (dname, keys) in enumerate(want.items()):
        j = next((i for kk in keys for i, b in enumerate(bones) if b["name"].lower() == kk), None)
        if j is None:
            j = next((i for kk in keys for i, b in enumerate(bones) if kk in b["name"].lower()), None)
        if j is None:
            continue
        wpos = char.world_bind[j - 1][:3, 3] if j > 0 else np.zeros(3)
        dummies.append({"id": 100 + k, "name": dname, "bone": j, "position": [round(float(x), 4) for x in wpos],
                        "forward": [0.0, 0.0, -1.0], "up": [0.0, 1.0, 0.0]})
        dnames[dname] = 100 + k
    model = {"dst": dst, "nodes": nodes, "meshes": out_meshes, "materials": materials, "textures": textures,
             "dummies": dummies, "dummy_names": dnames, "model_scale": 1.0, "nr_scale": 1.0, "body_fx": [],
             "model_prefab": cfg["unit"], "height_m": round(float(allp[:, 1].max()), 3)}
    (out / "model.json").write_text(json.dumps(model))
    print(f"{key} -> {out}: {len(nodes)} nodes, {len(out_meshes)} meshes, {len(allp)} vertices, {len(materials)} materials, "
          f"height {model['height_m']} m, x {allp[:, 0].min():.2f}..{allp[:, 0].max():.2f}, z {allp[:, 2].min():.2f}..{allp[:, 2].max():.2f}")
    # clips
    from hk_spline_encode import encode_clip
    clips = {}
    wanted = cfg.get("clips", {})
    for name, spec in wanted.items():
        h = ar.murmur64a(spec["animation"]) if not str(spec["animation"]).startswith("0x") else int(spec["animation"], 16)
        frames, travel, length, beats, additive = char.sample(h)
        cid = int(spec["id"])
        if spec.get("synth") == "fall_back":
            frames, travel, length = fall_back(frames, travel, length)
        elif spec.get("synth") == "hold":  # the clip's first pose held still for 1 s (tanks / turrets: no idle clip in HD2)
            n_ = int(FPS) + 1
            frames, travel, length = [frames[0]] * n_, ([[0.0, 0.0, 0.0, 0.0]] * n_ if travel else travel), 1.0
        auto_ = vehicle_ops(bones, name, spec, cfg, length)
        if spec.get("proc") or auto_:  # code-driven vehicle motion (turret, recoil, suspension, engine idle, roadwheels)
            proc_ = {**(spec.get("proc") or {})}
            drop_ = set(GAIT_ARMS) if any(o["bone"] in GAIT_ARMS for o in auto_) else set()  # the gait replaces the roster's mm bob
            proc_["ops"] = [o for o in proc_.get("ops", []) if o.get("bone") not in drop_] + auto_
            frames, length = procedural(bones, frames, length, proc_)
            travel = [[0.0, 0.0, 0.0, 0.0] for _ in frames] if travel else travel  # movement: the roster's travel_override
        if cfg.get("flight"):
            frames, length = flight(bones, frames, name, cfg)
            travel = [[0.0, 0.0, 0.0, 0.0] for _ in frames] if travel else travel
        turn_rate = None
        lift = float(cfg.get("lift_m", 0) or 0)
        if lift and frames and len(frames[0]) > 1:  # flyers (Gunship): the model hovers `lift_m` above its ground capsule
            frames = [[p_[0], ((p_[1][0][0], p_[1][0][1] + lift, p_[1][0][2]), p_[1][1], p_[1][2]), *p_[2:]] for p_ in frames]
        if spec.get("mirror"):
            frames = mirror(bones, frames)
        if spec.get("strip_yaw"):
            frames, turn_rate = strip_yaw(bones, frames, length)
            travel = [[0.0, 0.0, 0.0, 0.0] for _ in travel] if travel else travel
        rm = travel if spec.get("root_motion", True) and travel and any(abs(r[0]) + abs(r[2]) > 0.05 for r in travel) else None
        enc = encode_clip(frames, FPS, cid, dst, root_motion=rm)
        enc["source_entry"] = spec["animation"]
        (out / "clips" / f"{cid}.json").write_text(json.dumps(enc))
        dist = math.hypot(travel[-1][0], travel[-1][2]) if travel else 0.0
        tdir = [travel[-1][0] / dist, travel[-1][2] / dist] if dist > 1e-6 else [0.0, -1.0]
        clips[str(cid)] = {"name": name, "duration": round(length, 4), "loop": bool(spec.get("loop", False)),
                           "travel_mps": round(dist / length, 3) if (length and rm and spec.get("loop")) else 0.0,
                           "travel_dir": [round(tdir[0], 4), round(tdir[1], 4)],
                           "events": [{"time": round(t, 4), "function": char.thin.get(b_, f"{b_:08x}"), "string": "", "float": 0}
                                      for t, b_ in beats]}
        if turn_rate is not None:
            clips[str(cid)]["turn_deg_s"] = turn_rate
        if spec.get("turn_deg_s") is not None:  # a procedural turn-in-place clip (vehicles: the controller turns the body)
            clips[str(cid)]["turn_deg_s"] = float(spec["turn_deg_s"])
        if spec.get("attack"):  # the strike: the frame its hand / foot reaches furthest forward (-Z) in the first 70 %
            hit, reach = strike_time(bones, frames, spec.get("limbs", ["r_wrist", "l_wrist"]))
            if reach < -1e8 or hit <= 0.05:  # no wrists / the reach peaked on the first frame: the fastest limb's impact
                hit = strike_time_speed(bones, frames)
            clips[str(cid)]["hit_time"] = hit
            clips[str(cid)]["reach_m"] = reach
        print(f"  clip {cid} {name}: {length:.2f} s, travel {dist:.2f} m, beats {[e['function'] for e in clips[str(cid)]['events']]}"
              + (" ADDITIVE" if additive else ""))
    (out / "clips.json").write_text(json.dumps(clips, indent=1))
    manifest = [{"anim_id": int(k), "duration": v["duration"], "source_entry": wanted[v["name"]]["animation"], "status": "ok"}
                for k, v in sorted(clips.items(), key=lambda kv: int(kv[0]))]
    (out / "clips" / "manifest.json").write_text(json.dumps({"clips": manifest}, indent=1))
    (out / "materials.json").write_text(json.dumps(mat_report, indent=1))
    return out


def strike_time(bones, frames, limbs):
    """(time, forward reach in metres) of the frame where any of `limbs` is furthest forward (model space, the root
    travel excluded), searched in the first 70 % of the clip."""
    idx = [i for i, b in enumerate(bones) if b["name"] in limbs]
    best, best_t = -1e9, 0.0
    for f, pose in enumerate(frames[:max(2, int(len(frames) * .7))]):
        world = []
        for b, (t, q, sc) in zip(bones, pose):
            m = mat_of(np.asarray(t), np.asarray(q), np.asarray(sc))
            world.append(world[b["parent"]] @ m if b["parent"] >= 0 else m)
        for i in idx:
            fwd = -world[i][2, 3]
            if fwd > best:
                best, best_t = fwd, f / FPS
    return round(best_t, 4), round(float(best), 3)


def strike_time_speed(bones, frames):
    """Fallback strike time: the frame where any limb end (hand / foot / toe / claw / saw bone) moves fastest, between 15
    and 85 % of the clip - the swing's or stomp's impact. The wrist-reach test found no bones on the Hulks
    (r_hand_attach, feet) and its 0.0 s hit made the Bruiser's damage land before the blow (owner 2026-11-08)."""
    import re as re_
    idx = [i for i, b in enumerate(bones) if re_.search(r"hand|wrist|foot|toe|claw|saw|weapon", b["name"], re_.I)]
    if not idx or len(frames) < 4:
        return 0.6
    prev, best, best_f = None, -1.0, 0
    lo, hi = int(len(frames) * .15), max(int(len(frames) * .85), int(len(frames) * .15) + 2)
    for f, pose in enumerate(frames[:hi]):
        world = []
        for b, (t, q, sc) in zip(bones, pose):
            m = mat_of(np.asarray(t), np.asarray(q), np.asarray(sc))
            world.append(world[b["parent"]] @ m if b["parent"] >= 0 else m)
        pts = np.array([world[i][:3, 3] for i in idx])
        if prev is not None and f >= lo:
            v = float(np.max(np.linalg.norm(pts - prev, axis=1)))
            if v > best:
                best, best_f = v, f
        prev = pts
    return round((best_f + 1) / FPS, 4)


def _worlds(bones, pose):
    world = []
    for b, (t, q, sc) in zip(bones, pose):
        m = mat_of(np.asarray(t), np.asarray(q), np.asarray(sc))
        world.append(world[b["parent"]] @ m if b["parent"] >= 0 else m)
    return world


def heading(bones, pose, name="root"):
    """Heading (degrees about +Y) of a bone's forward (-Z) in model space."""
    i = next((k for k, b in enumerate(bones) if b["name"] == name), 1)
    f = _worlds(bones, pose)[i][:3, :3] @ np.array([0.0, 0.0, -1.0])
    return math.degrees(math.atan2(-f[0], -f[2]))


def strip_yaw(bones, frames, length):
    """HD2 turn-in-place clip -> the same footwork without the turn: the Master node counter-rotates the root's heading
    change, so the body keeps facing forward and the DLL turns the character at the clip's own rate (HD2 drives the
    turn from the clip; Nightreign's DLL-driven bodies are yawed by the controller). Returns (frames, turn deg/s)."""
    h0 = heading(bones, frames[0])
    out, total = [], 0.0
    for pose in frames:
        d = (heading(bones, pose) - h0 + 180) % 360 - 180
        if abs(d - total) > 90:  # unwrap past +-180
            d += 360 if d < total else -360
        total = d
        a = math.radians(-d)
        out.append([((0.0, 0.0, 0.0), (0.0, math.sin(a / 2), 0.0, math.cos(a / 2)), (1.0, 1.0, 1.0))] + list(pose[1:]))
    return out, round(total / max(1e-3, length), 2)


def partner(name):
    """Mirror partner by HD2's side tokens: l_elbow <-> r_elbow, attach_l_hand <-> attach_r_hand, r_elbow_attach ..."""
    parts = name.split("_")
    sw = ["r" if x == "l" else "l" if x == "r" else x for x in parts]
    return "_".join(sw)


def mirror(bones, frames):
    """Left / right mirror of a clip (HD2 mirrors its turn clips at runtime; Nightreign cannot): every bone takes its
    partner's model-space transform reflected across X (S W S, S = diag(-1, 1, 1)), then back to locals."""
    idx = {b["name"]: i for i, b in enumerate(bones)}
    pmap = [idx.get(partner(b["name"]), i) for i, b in enumerate(bones)]
    S = np.diag([-1.0, 1.0, 1.0, 1.0])
    out = []
    for pose in frames:
        w = _worlds(bones, pose)
        mw = [S @ w[pmap[i]] @ S for i in range(len(bones))]
        loc = []
        for i, b in enumerate(bones):
            m = mw[i] if b["parent"] < 0 else np.linalg.inv(mw[b["parent"]]) @ mw[i]
            t, q, sc = trs_of(m)
            loc.append((tuple(map(float, t)), tuple(map(float, q)), tuple(map(float, sc))))
        out.append(loc)
    return out


def find_turns(char, bones, min_deg=50):
    """The unit's turn-in-place clips: state-machine animations with no root travel whose root heading turns at least
    `min_deg` (HD2 stores right turns; left turns are its runtime mirror). [(hash, length, degrees)] by turn rate."""
    found = []
    for h in char.animation_hashes():
        try:
            frames, travel, length, beats, additive = char.sample(h)
        except Exception:
            continue
        if additive or length <= 0 or length > 2.0 or (travel and math.hypot(travel[-1][0], travel[-1][2]) > 0.3):
            continue
        _, rate = strip_yaw(bones, frames, length)
        if abs(rate * length) >= min_deg:
            found.append((h, round(length, 3), round(rate * length, 1)))
    return sorted(found, key=lambda x: abs(x[2] / x[1]))


def pose_distance(a, b):
    """Sum of the local rotation differences (radians) of two poses."""
    d = 0.0
    for (_, qa, _), (_, qb, _) in zip(a, b):
        d += 2 * math.acos(min(1.0, abs(float(np.dot(qa, qb)))))
    return d


def pick_turns(char, bones, ref_hash, turns=None):
    """For the unit's stance (`ref_hash` = its combat idle), the turn-in-place clips TurnL / TurnR (slow, ~90 deg/s)
    and TurnLFast / TurnRFast (~180 deg/s): of HD2's turn clips (one set per wielded weapon / guard stance) the one
    whose first frame is closest to the stance's pose. {name: (hash, length, degrees)}."""
    ref = char.sample(ref_hash)[0][0]
    turns = turns if turns is not None else find_turns(char, bones)
    out = {}
    for name, sign, fast in (("TurnL", -1, False), ("TurnR", 1, False), ("TurnLFast", -1, True), ("TurnRFast", 1, True)):
        cands = [t for t in turns if (t[2] > 0) == (sign > 0) and ((abs(t[2] / t[1]) > 135) == fast)]
        if cands:
            out[name] = min(cands, key=lambda t: pose_distance(ref, char.sample(t[0])[0][0]))
    return out


def fall_back(frames, travel, length, fall_s=0.6, hold_s=1.6):
    """HD2 bots ragdoll on death; Nightreign needs a death clip: the stagger's frames, then the Master node tips over
    backwards about the heels (forward is -Z, so the head goes to +Z) and the body lies 0.3 m up (its thickness)."""
    last = frames[-1]
    out = list(frames)
    n_fall, n_hold = int(fall_s * FPS), int(hold_s * FPS)
    for k in range(1, n_fall + n_hold + 1):
        u = min(1.0, k / n_fall)
        e = u * u * (3 - 2 * u)  # ease in/out
        ang = math.radians(88) * e
        q = (math.sin(ang / 2), 0.0, 0.0, math.cos(ang / 2))  # +X rotation: up (Y) tips towards +Z (backwards)
        pose = [((0.0, 0.3 * e, 0.0), q, (1.0, 1.0, 1.0))] + list(last[1:])
        out.append(pose)
    travel = list(travel) + [travel[-1]] * (n_fall + n_hold) if travel else travel
    return out, travel, length + (n_fall + n_hold) / FPS


def list_states(key):
    cfg = roster()["units"][key]
    char = Character(key, cfg)
    sm = char.states()
    ev = {h: char.thin.get(h, f"{h:08x}") for h in (sm or {}).get("events", [])}
    for li, layer in enumerate((sm or {}).get("layers", [])):
        print(f"layer {li} default {layer['default']}: {len(layer['states'])} states")
        for si, s in enumerate(layer["states"]):
            anims = [char.name(a) for a in s["animations"]]
            trans = {char.thin.get(e, f"{e:08x}"): t["to"] for e, t in s["transitions"].items()}
            print(f"  {si:3d} {char.name(s['name'])[:40]:40s} type {s['type']} loop {int(s['loop'])} add {int(s['additive'])} "
                  f"{anims} -> {trans}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("key")
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--turns", action="store_true", help="list the turn-in-place clips found in the state machine")
    a = ap.parse_args()
    if a.list:
        list_states(a.key)
    elif a.turns:
        ch = Character(a.key, roster()["units"][a.key])
        bones = ch.skeleton()
        cfg_ = roster()["units"][a.key]
        ref = cfg_["clips"].get("CombatIdle", cfg_["clips"]["Idle"])["animation"]
        picked = pick_turns(ch, bones, int(ref, 16) if ref.startswith("0x") else ar.murmur64a(ref))
        for n, (h, length, deg) in picked.items():
            print(f"{n}: 0x{h:016x} {length:.2f} s {deg:+.0f} deg ({deg / length:+.0f} deg/s)")
    else:
        extract(a.key)
