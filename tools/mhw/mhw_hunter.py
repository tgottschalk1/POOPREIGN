"""MONSTER HUNTER: WORLD hunter motions -> Nightreign player (c0000) clips.

    tools/.venv/Scripts/python.exe tools/mhw/mhw_hunter.py <bank> <motion>[,<motion>...] [--png]

Banks: "wp00" = hm/wp/wp00/mot/w00_00 (Great Sword), "coNN_MM" = hm/common/mot/coNN_MM (shared hunter motions:
locomotion, evade, ...). Source skeleton = the hunter's base armor (pl/m_equip/pl001_0000 body / arm / leg / wst):
every bone's *function* id is what the LMT tracks address. Space conversion as for monsters (mhw_extract.py): mirror Z,
metres; MHW's left (+X) then lands on Nightreign's L_ bones.

Retarget (hunter T-pose -> c0000 A-pose):
  1. bone map by function (spine, neck, head, clavicle / arm / hand, legs, five 3-joint fingers per hand);
  2. "matched rest": c0000's rest is bent limb by limb until each mapped bone points the way the hunter's rest bone
     does (minimal-arc rotation, top-down), so the T-pose maps onto a T-pose;
  3. per frame: target world rotation = source world rotation x (source rest^-1 x matched rest); positions keep
     c0000's own bone lengths; the pelvis follows the hunter's pelvis scaled by hip height. Unmapped c0000 helper
     bones keep their rest offset from their parent.
Root track (bone -1): horizontal travel -> root motion samples [x, 0, z, yaw] (cumulative, in the clip's start frame),
height / pitch / roll stay in the pose (Master).
"""
import argparse
import json
import math
from pathlib import Path
import sys

import numpy as np
from scipy.spatial.transform import Rotation as R

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(ROOT / "tools/ror2"))
import mhw_lmt  # noqa: E402
import mhw_mod3  # noqa: E402
from mhw_clips import bind_trs, nr_point, nr_quat  # noqa: E402

FILES = ROOT / "extracted/mhw/files"
ARMOR = FILES / "pl/m_equip/pl001_0000"
PARTS = ["body", "arm", "leg", "wst"]
NR_SKELETON = ROOT / "extracted/weapons/skel/NR.json"
SRC_FPS, FPS = 60.0, 30.0

MAP = {13: "Pelvis", 1: "Spine", 2: "Spine2", 3: "Neck", 4: "Head",
       5: "L_Clavicle", 6: "L_UpperArm", 7: "L_Forearm", 8: "L_Hand",
       9: "R_Clavicle", 10: "R_UpperArm", 11: "R_Forearm", 12: "R_Hand",
       14: "L_Thigh", 15: "L_Calf", 16: "L_Foot", 17: "L_Toe0",
       18: "R_Thigh", 19: "R_Calf", 20: "R_Foot", 21: "R_Toe0"}
# NR finger names: L_Finger0 / L_Finger01 / L_Finger02 (finger index then joint index)
for side, base in (("L", 31), ("R", 48)):
    for finger, start in enumerate((base, base + 3, base + 6, base + 10, base + 13)):
        MAP[start] = f"{side}_Finger{finger}"
        MAP[start + 1] = f"{side}_Finger{finger}1"
        MAP[start + 2] = f"{side}_Finger{finger}2"
# chains whose rest direction is matched (bone -> child that defines its direction)
DIRECTION = {5: 6, 6: 7, 7: 8, 9: 10, 10: 11, 11: 12, 14: 15, 15: 16, 16: 17, 18: 19, 19: 20, 20: 21,
             31: 32, 32: 33, 34: 35, 35: 36, 37: 38, 38: 39, 41: 42, 42: 43, 44: 45, 45: 46,
             48: 49, 49: 50, 51: 52, 52: 53, 54: 55, 55: 56, 58: 59, 59: 60, 61: 62, 62: 63}


def mat(t, q, s=(1.0, 1.0, 1.0)):
    m = np.eye(4)
    m[:3, :3] = R.from_quat(q).as_matrix() * np.array(s)
    m[:3, 3] = t
    return m


def rot_only(m):
    r = m[:3, :3] / np.maximum(np.linalg.norm(m[:3, :3], axis=0), 1e-9)
    return r


def hunter_skeleton():
    """[{function, parent (function or -1), t, q, s (NR space local rest)}] in parent-first order."""
    bones = {}
    for part in PARTS:
        skel = mhw_mod3.read(ARMOR / part / "mod" / f"m_{part}001_0000.mod3", lods=())[0]
        for b in skel:
            if b.function in bones or b.function < 0:
                continue
            parent = skel[b.parent].function if 0 <= b.parent < len(skel) else -1
            t, q, s = bind_trs(b)
            bones[b.function] = {"function": b.function, "parent": parent, "t": nr_point(t), "q": nr_quat(q),
                                 "s": tuple(float(abs(v)) for v in s)}
    order, seen = [], set()

    def visit(f):
        if f in seen or f not in bones:
            return
        p = bones[f]["parent"]
        if p in bones and p != f:
            visit(p)
        seen.add(f)
        order.append(bones[f])
    for f in sorted(bones):
        visit(f)
    return order


def nr_skeleton():
    bones = json.loads(NR_SKELETON.read_text())["bones"]
    for b in bones:
        b["local"] = mat(b["t"][:3], b["r"], b["s"][:3])
    return bones


def worlds(bones, locals_):
    out = []
    for i, b in enumerate(bones):
        out.append(out[b["parent"]] @ locals_[i] if b["parent"] >= 0 else locals_[i])
    return out


class Retarget:
    def __init__(self, left=False):
        # left: L_Weapon follows MHW's left weapon bone too (weapons with a left-hand piece; the Great Sword keeps
        # c0000's own L_Weapon, its clips predate this)
        self.left = left
        self.src = hunter_skeleton()
        self.src_index = {b["function"]: i for i, b in enumerate(self.src)}
        self.dst = nr_skeleton()
        self.dst_index = {b["name"]: i for i, b in enumerate(self.dst)}
        missing = [n for n in MAP.values() if n not in self.dst_index]
        if missing:
            raise RuntimeError(f"c0000 lacks {missing}")
        self.map = {f: self.dst_index[n] for f, n in MAP.items() if f in self.src_index}
        self.src_rest = self.src_world({})
        # matched rest: bend c0000's rest so every mapped chain points like the hunter's rest
        local = [b["local"].copy() for b in self.dst]
        world = worlds(self.dst, local)
        by_dst = {d: f for f, d in self.map.items()}
        for i, b in enumerate(self.dst):
            f = by_dst.get(i)
            if f is None or f not in DIRECTION or DIRECTION[f] not in self.map:
                continue
            world = worlds(self.dst, local)
            child = self.map[DIRECTION[f]]
            d_t = world[child][:3, 3] - world[i][:3, 3]
            d_s = self.src_rest[DIRECTION[f]][:3, 3] - self.src_rest[f][:3, 3]
            if np.linalg.norm(d_t) < 1e-6 or np.linalg.norm(d_s) < 1e-6:
                continue
            delta = self._arc(d_t, d_s)
            w = world[i].copy()
            w[:3, :3] = delta @ w[:3, :3]
            parent = world[b["parent"]] if b["parent"] >= 0 else np.eye(4)
            local[i] = np.linalg.inv(parent) @ w
        self.matched_local = local
        self.matched = worlds(self.dst, local)
        self.offset = {f: rot_only(self.src_rest[f]).T @ rot_only(self.matched[d]) for f, d in self.map.items()}
        # The hunter's rest pose sits at the hips (pelvis height 0); scale pelvis travel by leg length instead.
        leg_t = np.linalg.norm(self.matched[self.dst_index["L_Thigh"]][:3, 3] - self.matched[self.dst_index["L_Foot"]][:3, 3])
        leg_s = np.linalg.norm(self.src_rest[14][:3, 3] - self.src_rest[16][:3, 3])
        self.hip_ratio = leg_t / max(leg_s, 1e-6)
        self.spine_offset = self.matched[self.dst_index["Spine"]][:3, 3] - self.matched[self.dst_index["Pelvis"]][:3, 3]

    @staticmethod
    def _arc(a, b):
        a, b = a / np.linalg.norm(a), b / np.linalg.norm(b)
        v, c = np.cross(a, b), float(np.dot(a, b))
        if c < -0.9999:
            axis = np.cross(a, [1, 0, 0]) if abs(a[0]) < 0.9 else np.cross(a, [0, 1, 0])
            return R.from_rotvec(math.pi * axis / np.linalg.norm(axis)).as_matrix()
        k = np.array([[0, -v[2], v[1]], [v[2], 0, -v[0]], [-v[1], v[0], 0]])
        return np.eye(3) + k + k @ k / (1 + c)

    def src_world(self, pose):
        """{function: 4x4 world} for a pose {function: (t, q, s)} (missing functions at rest)."""
        out = {}
        for b in self.src:
            t, q, s = pose.get(b["function"], (b["t"], b["q"], b["s"]))
            m = mat(t, q, s)
            out[b["function"]] = out[b["parent"]] @ m if b["parent"] in out else m
        return out

    # The weapon (2026-11-29, owner: "the player doesn't fully grasp the handle", "the sword doesn't touch the ground"):
    # MHW hangs the sword on the hunter's weapon bone (function 47, child of R_Hand, ~10 cm off the palm, its own
    # angle and animated in some motions); c0000's R_Weapon kept its own static rest offset, so the blade sat at the
    # wrong angle / place in the hand. R_Weapon now follows MHW's weapon bone: position = c0000 hand + MHW hand->weapon
    # offset x the body ratio (WEAPON_SCALE), rotation = MHW's weapon frame mapped onto Nightreign's weapon mount
    # (body dummy 20 / 24 on R_Weapon = R_Weapon turned 180 degrees about Z; model Y up, Z forward) and the sword
    # model's own axes (tools/weapons/mhw_weapon_model.to_nr: MHW (x, y, z) -> NR (x, -z, -y) before the dummy).
    WEAPON_FN = 47
    WEAPON_SCALE = 1.14
    MOUNT = np.diag([-1.0, -1.0, 1.0])          # dummy 20 / 24 in R_Weapon's frame
    MODEL = np.array([[1.0, 0, 0], [0, 0, -1.0], [0, -1.0, 0]])   # to_nr direction map (MHW model -> NR model)
    NRPT = np.diag([1.0, 1.0, -1.0])            # nr_point / nr_quat axis map (MHW -> NR space)

    LEFT_WEAPON_FN = 30  # the left hand's weapon bone (child of L_Hand fn 8): shields, the second dual blade

    def weapon_world(self, src, hand_world, fn=None, hand_fn=12):
        """c0000 R_Weapon (or L_Weapon: fn 30 / hand 8) world for a source pose (None without MHW's weapon bone)."""
        fn = self.WEAPON_FN if fn is None else fn
        if fn not in src or hand_fn not in src:
            return None
        W, H = src[fn], src[hand_fn]
        rot = rot_only(W) @ self.NRPT @ self.MODEL.T @ self.MOUNT.T
        out = np.eye(4)
        out[:3, :3] = rot
        out[:3, 3] = hand_world[:3, 3] + (W[:3, 3] - H[:3, 3]) * self.WEAPON_SCALE
        return out

    def frame(self, src):
        """Source worlds -> c0000 local (t, q, s) per bone.

        Rotation retarget (every mapped bone takes the source world rotation), then two-bone arm IK: both hands go
        where MHW's hands are (source hand offset from the pelvis x WEAPON_SCALE), so a two-handed weapon is held as in
        MHW - with rotations alone c0000's longer torso / different arms left the hands (and the sword planted by
        the overhead slash) ~0.6 m off (owner 2026-11-29: handle not grasped, blade not touching the ground)."""
        world = self._pass(src, {})
        over = {}
        pelvis = self.dst_index["Pelvis"]
        for side, fn in (("R", 12), ("L", 8)):
            if fn not in src or 13 not in src:
                continue
            u, f, hnd = (self.dst_index[f"{side}_UpperArm"], self.dst_index[f"{side}_Forearm"], self.dst_index[f"{side}_Hand"])
            target = world[pelvis][:3, 3] + (src[fn][:3, 3] - src[13][:3, 3]) * self.WEAPON_SCALE
            S, E, H = world[u][:3, 3], world[f][:3, 3], world[hnd][:3, 3]
            a, b = np.linalg.norm(E - S), np.linalg.norm(H - E)
            to = target - S
            d = float(np.clip(np.linalg.norm(to), abs(a - b) + 1e-4, a + b - 1e-4))
            uhat = to / max(np.linalg.norm(to), 1e-9)
            pole = (E - S) - uhat * np.dot(E - S, uhat)
            if np.linalg.norm(pole) < 1e-6:
                continue
            pole /= np.linalg.norm(pole)
            cos_a = np.clip((a * a + d * d - b * b) / (2 * a * d), -1, 1)
            E2 = S + a * (cos_a * uhat + np.sqrt(1 - cos_a * cos_a) * pole)
            dU = self._arc(E - S, E2 - S)
            T2 = S + uhat * d
            dF = self._arc(dU @ (H - E), T2 - E2)
            over[u] = dU @ rot_only(world[u])
            over[f] = dF @ dU @ rot_only(world[f])
        if over:
            world = self._pass(src, over)
        out = []
        for i, b in enumerate(self.dst):
            parent = world[b["parent"]] if b["parent"] >= 0 else np.eye(4)
            local = np.linalg.inv(parent) @ world[i]
            scale = np.linalg.norm(local[:3, :3], axis=0)
            q = R.from_matrix(local[:3, :3] / np.maximum(scale, 1e-9)).as_quat()
            out.append((tuple(float(v) for v in local[:3, 3]), tuple(float(v) for v in q),
                        tuple(float(v) for v in scale)))
        return out, world

    def _pass(self, src, over):
        """c0000 worlds: mapped bones take the source world rotation (or `over` {index: rotation}), positions follow
        the matched rest chain; the pelvis travels with the source; R_Weapon follows MHW's weapon bone."""
        world = []
        pelvis = self.dst_index["Pelvis"]
        weapon = self.dst_index.get("R_Weapon")
        hand = self.dst_index.get("R_Hand")
        lweapon = self.dst_index.get("L_Weapon")
        lhand = self.dst_index.get("L_Hand")
        spine = self.dst_index.get("Spine", -1)
        by_dst = {d: f for f, d in self.map.items()}
        for i, b in enumerate(self.dst):
            parent = world[b["parent"]] if b["parent"] >= 0 else np.eye(4)
            w = parent @ self.matched_local[i]
            f = by_dst.get(i)
            if i in over:
                w = w.copy()
                w[:3, :3] = over[i]
            elif f is not None and f in src:
                w = w.copy()
                w[:3, :3] = rot_only(src[f]) @ self.offset[f]
            if i == pelvis and 13 in src:
                w[:3, 3] = src[13][:3, 3] * self.hip_ratio
            # c0000's Spine is not a child of Pelvis (both hang off RootPos): it follows the travelling pelvis with
            # its rest offset, or every crouching move left the upper body standing (MHW's spine starts at the pelvis)
            if i == spine and pelvis < i and 13 in src:
                w = w.copy()
                w[:3, 3] = world[pelvis][:3, 3] + self.spine_offset
            if i == weapon and hand is not None and hand < i:
                ww = self.weapon_world(src, world[hand])
                if ww is not None:
                    w = ww
            if self.left and i == lweapon and lhand is not None and lhand < i:
                ww = self.weapon_world(src, world[lhand], self.LEFT_WEAPON_FN, 8)
                if ww is not None:
                    w = ww
            world.append(w)
        return world


def lmt_path(bank):
    if bank.startswith("wp") and bank[2:].isdigit():  # wpNN = hm/wp/wpNN/mot/wNN_00 (weapon type NN, MHW order)
        return FILES / f"hm/wp/{bank}/mot/w{bank[2:]}_00/w{bank[2:]}_00.lmt"
    return FILES / f"hm/common/mot/{bank}/{bank}.lmt"


_LMT = {}


def motion(bank, index):
    if bank not in _LMT:
        _LMT[bank] = mhw_lmt.read(lmt_path(bank))[1]
    return _LMT[bank][index]


def yaw_of(q):
    x, y, z, w = q
    return math.atan2(2 * (w * y + x * z), 1 - 2 * (y * y + x * x))


SOURCE_WORLDS = []  # last convert()'s source poses (preview)


def convert(rt, bank, index, anim_id, start=0.0):
    """One MHW motion -> (frames, root_motion, meta) for encode_clip. start: first source frame (60 fps) - MHW's link
    motions enter the next motion part-way (e.g. the Rising Slash's link 121 starts the Wide Slash at frame 44)."""
    SOURCE_WORLDS.clear()
    mot = motion(bank, index)
    tracks = {}
    for t in mot.tracks:
        tracks.setdefault(t.bone, {})[t.usage % 3] = t
    n = max(2, int(round((mot.frames - start) * FPS / SRC_FPS)) + 1)
    root = tracks.get(-1, {})
    p0 = nr_point(mhw_lmt.sample(root[1], float(start))[:3]) if 1 in root else (0.0, 0.0, 0.0)
    q0 = nr_quat(tuple(mhw_lmt.sample(root[0], float(start)))) if 0 in root else (0.0, 0.0, 0.0, 1.0)
    yaw0 = yaw_of(q0)
    frames, root_motion, yaws = [], [], []
    prev_yaw = 0.0
    for k in range(n):
        f = min(float(mot.frames), start + k * SRC_FPS / FPS)
        p = nr_point(mhw_lmt.sample(root[1], f)[:3]) if 1 in root else (0.0, 0.0, 0.0)
        q = nr_quat(tuple(mhw_lmt.sample(root[0], f))) if 0 in root else (0.0, 0.0, 0.0, 1.0)
        yaw = yaw_of(q) - yaw0
        while yaw - prev_yaw > math.pi:
            yaw -= 2 * math.pi
        while yaw - prev_yaw < -math.pi:
            yaw += 2 * math.pi
        prev_yaw = yaw
        # horizontal travel in the clip's start frame; yaw handed to the reference frame (w)
        dx, dz = p[0] - p0[0], p[2] - p0[2]
        c, s = math.cos(-yaw0), math.sin(-yaw0)
        root_motion.append([dx * c - dz * s, 0.0, dx * s + dz * c, yaw])
        yaws.append(yaw)
        # pose in the character frame: root keeps height + pitch / roll, not travel or yaw
        q_noyaw = (R.from_euler("y", -yaw_of(q)) * R.from_quat(q)).as_quat()
        pose = {}
        for fn, tr in tracks.items():
            if fn < 0:
                continue
            b = rt.src[rt.src_index[fn]] if fn in rt.src_index else None
            if b is None:
                continue
            t_ = nr_point(mhw_lmt.sample(tr[1], f)[:3]) if 1 in tr else b["t"]
            q_ = nr_quat(tuple(mhw_lmt.sample(tr[0], f))) if 0 in tr else b["q"]
            s_ = tuple(float(abs(v)) for v in mhw_lmt.sample(tr[2], f)[:3]) if 2 in tr else b["s"]
            pose[fn] = (t_, q_, s_)
        src = rt.src_world(pose)
        base = mat((0.0, p[1], 0.0), q_noyaw)
        src = {fn: base @ m for fn, m in src.items()}
        frame, _ = rt.frame(src)
        frames.append(frame)
        SOURCE_WORLDS.append(src)
    meta = {"bank": bank, "motion": index, "start": start, "src_frames": mot.frames, "loop_frame": mot.loop_frame, "frames": n,
            "duration": (n - 1) / FPS, "yaw_total": yaws[-1], "travel": root_motion[-1][:3]}
    return frames, root_motion, meta


def main():
    from hk_spline_encode import encode_clip
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("bank")
    ap.add_argument("motions")
    ap.add_argument("--out", default=str(ROOT / "extracted/mhw/hunter/clips"))
    ap.add_argument("--png", action="store_true")
    a = ap.parse_args()
    rt = Retarget()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    for m in map(int, a.motions.split(",")):
        frames, rm, meta = convert(rt, a.bank, m, 0)
        enc = encode_clip(frames, FPS, 0, "c0000", root_motion=rm, nr_name=f"{a.bank}_{m:03d}")
        (out / f"{a.bank}_{m:03d}.json").write_text(json.dumps({**enc, "meta": meta}))
        print(f"{a.bank} {m}: {meta['frames']} frames, travel {np.round(meta['travel'], 2)}, yaw {math.degrees(meta['yaw_total']):.0f} deg")
        if a.png:
            preview(rt, frames, out / f"{a.bank}_{m:03d}.png")


def preview(rt, frames, path, picks=6):
    """Side + front stick figures of c0000 at a few frames (visual retarget check)."""
    from PIL import Image, ImageDraw
    n = len(frames)
    idx = [round(i * (n - 1) / max(1, picks - 1)) for i in range(picks)]
    img = Image.new("RGB", (220 * picks, 460), (24, 24, 28))
    d = ImageDraw.Draw(img)
    for col, k in enumerate(idx):
        local = [mat(t, q, s) for t, q, s in frames[k]]
        w = worlds(rt.dst, local)
        for view, (ax, oy) in enumerate(((0, 220), (2, 450))):
            for i, b in enumerate(rt.dst):
                if b["parent"] < 0 or any(x in b["name"] for x in ("Xtra", "Target", "Dummy", "eye")):
                    continue
                a_, b_ = w[b["parent"]][:3, 3], w[i][:3, 3]
                x0, y0 = 110 + col * 220 + a_[ax] * 100, oy - a_[1] * 100
                x1, y1 = 110 + col * 220 + b_[ax] * 100, oy - b_[1] * 100
                colr = (255, 120, 120) if b["name"].startswith("L_") else (120, 160, 255) if b["name"].startswith("R_") else (230, 230, 230)
                d.line((x0, y0, x1, y1), fill=colr, width=2)
        d.text((col * 220 + 6, 4), f"frame {k}", fill=(200, 200, 200))
        if k < len(SOURCE_WORLDS):  # the hunter's own pose (grey-green), same scale, beside the side view
            src = SOURCE_WORLDS[k]
            for b in rt.src:
                if b["parent"] not in src or b["function"] > 63:
                    continue
                a_, b_ = src[b["parent"]][:3, 3] * rt.hip_ratio, src[b["function"]][:3, 3] * rt.hip_ratio
                for ax, oy, dx in ((0, 220, 60), (2, 450, 60)):
                    d.line((110 + col * 220 + dx + a_[ax] * 100, oy - a_[1] * 100, 110 + col * 220 + dx + b_[ax] * 100,
                            oy - b_[1] * 100), fill=(110, 170, 110), width=1)
    img.save(path)


if __name__ == "__main__":
    main()
