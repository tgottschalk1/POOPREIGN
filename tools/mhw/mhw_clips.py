"""MHW LMT motions -> Nightreign clip JSON (tools/ror2/hk_spline_encode.encode_clip), same conventions as the model
(tools/mhw/mhw_extract.py: mirror Z, metres).

    tools/.venv/Scripts/python.exe tools/mhw/mhw_clips.py em002 --motions 0:1,2:1 [--all]

MHW motions run at 60 frames per second (reference lab); clips are sampled at 30 fps. Clip id = 10000 + bank * 1000
+ motion. Root track (bone -1):
- horizontal translation -> root motion samples [x, 0, z, 0] (the engine moves the character, with collision), written
  in the clip's *turning* frame (each step un-turned by the root yaw reached so far), because the root turn is applied
  as the character's heading (boss_ai clip turns), not in the pose;
- yaw -> `yaw_curve` (radians from the start heading, unwrapped). The pose never carries it: a turn in the pose had to
  be handed to the heading when the clip ended, which snaps once clips blend into each other (TAE blend events);
- pitch / roll and the height -> the Master node (a flying monster's capsule stays on the ground, the body hovers, no
  fight with Nightreign's gravity).
`.mbd` (one per LMT bank): per-motion default interpolation frames (in, out) at 60 fps, the blend MHW uses when a motion
starts / ends (`blend_frames`).
"""
import argparse
import json
import math
from pathlib import Path
import re
import struct
import sys

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(ROOT / "tools/ror2"))
import mhw_lmt  # noqa: E402
import mhw_mod3  # noqa: E402
from hk_spline_encode import encode_clip  # noqa: E402

SRC_FPS, FPS, SCALE = 60.0, 30.0, 0.01


def clip_id(bank, motion):
    return 10000 + bank * 1000 + motion


def nr_quat(q):
    x, y, z, w = q
    n = math.sqrt(x * x + y * y + z * z + w * w) or 1.0
    return (-x / n, -y / n, z / n, w / n)


def nr_point(p):
    return (p[0] * SCALE, p[1] * SCALE, -p[2] * SCALE)


def bind_trs(bone):
    m = bone.local
    t = (m[3, 0], m[3, 1], m[3, 2])
    rows = m[:3, :3] / np.maximum(np.linalg.norm(m[:3, :3], axis=1, keepdims=True), 1e-9)
    col = rows.T  # row-vector matrix -> column rotation
    w = math.sqrt(max(0.0, 1 + col[0, 0] + col[1, 1] + col[2, 2])) / 2
    if w > 1e-4:
        q = ((col[2, 1] - col[1, 2]) / (4 * w), (col[0, 2] - col[2, 0]) / (4 * w), (col[1, 0] - col[0, 1]) / (4 * w), w)
    else:  # 180 degree turn: fall back to a robust conversion
        from ror2_unity import mat_to_quat
        q = tuple(mat_to_quat(col))
    s = tuple(np.linalg.norm(m[:3, :3], axis=1))
    return t, q, s


def qmul(a, b):
    """Hamilton product of (x, y, z, w) quaternions: a then... (a * b applies b first)."""
    ax, ay, az, aw = a
    bx, by, bz, bw = b
    return (aw * bx + ax * bw + ay * bz - az * by, aw * by - ax * bz + ay * bw + az * bx,
            aw * bz + ax * by - ay * bx + az * bw, aw * bw - ax * bx - ay * by - az * bz)


def rotate_y(p, angle):
    """(x, z) of point p turned by `angle` about +Y (the yaw_of convention)."""
    c, s = math.cos(angle), math.sin(angle)
    return p[0] * c + p[2] * s, -p[0] * s + p[2] * c


def yaw_of(q):
    x, y, z, w = q
    return math.atan2(2 * (w * y + x * z), 1 - 2 * (y * y + x * x))


def blend_frames(em, variant="00"):
    """{(bank, motion): (in, out)} default interpolation frames (60 fps) from the banks' .mbd files.
    Layout (version 0x18091001): u32 version, u32 ?, u32 record count, u32 0, then records: u32 motion, u32 block count,
    8 bytes 0, blocks; the first block is the motion's default ('Default', 16-byte name, u32 in, u32 out, f32 speed,
    u32 curve, ...); further blocks override it for named source banks (not used). Anchored on the 'Default' names."""
    out = {}
    for path in sorted((ROOT / "extracted/mhw/files/em" / em / variant / "mot").glob(f"{em}_*/{em}_*.mbd")):
        m_ = re.search(r"_(\d\d)\.mbd$", path.name)
        if not m_:
            continue
        bank, raw = int(m_.group(1)), path.read_bytes()
        for m in re.finditer(rb"Default\0{9}", raw):
            o = m.start() - 16
            if o < 16:
                continue
            motion, blocks, z1, z2 = struct.unpack_from("<4I", raw, o)
            if z1 or z2 or not 1 <= blocks <= 16:
                continue
            fin, fout = struct.unpack_from("<II", raw, m.start() + 16)
            if fin <= 600 and fout <= 600:
                out[(bank, motion)] = (fin, fout)
    return out


def root_yaw(em, bank, motion, variant="00", step=2):
    """Root turn of a motion (Nightreign sign, degrees from the start heading, unwrapped) every `step` source frames."""
    mot = _lmt(em, variant, bank).get(motion)
    if mot is None:
        return None
    rt = {t.usage % 3: t for t in mot.tracks if t.bone == -1}
    if 0 not in rt:
        return [0.0] * (int(mot.frames) // step + 1)
    out, y0, prev = [], None, 0.0
    for f in range(0, int(mot.frames) + 1, step):
        y = yaw_of(nr_quat(tuple(mhw_lmt.sample(rt[0], f))))
        y0 = y if y0 is None else y0
        prev = prev + math.remainder(y - y0 - prev, 2 * math.pi)
        out.append(math.degrees(prev))
    return out


def lift_at(lift, bm, u):
    """Flight lift (m) of motion bm at clip fraction u (0..1): a constant, or a (start, end[, fraction]) ramp (flight_lift): a clip its
    chain cuts early reaches the end value at the cut and holds it."""
    v = (lift or {}).get(bm, 0.0)
    if isinstance(v, (list, tuple)):
        return float(v[0]) + (float(v[1]) - float(v[0])) * min(1.0, max(0.0, u / (v[2] if len(v) > 2 else 1.0)))
    return float(v)


def root_height(em, bank, motion, variant="00", step=4):
    """Root track height (m) every `step` source frames, or None for a missing motion."""
    mot = _lmt(em, variant, bank).get(motion)
    if mot is None:
        return None
    rt = {t.usage % 3: t for t in mot.tracks if t.bone == -1}
    if 1 not in rt:
        return [0.0]
    return [float(mhw_lmt.sample(rt[1], f)[1]) * SCALE for f in sorted({*range(0, int(mot.frames) + 1, step), int(mot.frames)})]


_POSE_SKEL = {}


def function_nodes(em, variant="00"):
    """{bone function: model node}"""
    if (em, variant) not in _POSE_SKEL:
        _POSE_SKEL[em, variant] = mhw_mod3.read(ROOT / "extracted/mhw/files/em" / em / variant / "mod" / f"{em}_{variant}.mod3", lods=())[0]
    return {b.function: b.index + 1 for b in _POSE_SKEL[em, variant] if b.function >= 0}


def pose_model(em, bank, motion, src_frame, lift=0.0, variant="00"):
    """World matrices (4x4, column vectors, Nightreign model space = the character frame) of every model node at a source
    frame, exactly as the clip poses them: node 0 = Master (height + lift, pitch / roll, no root yaw), node i + 1 =
    skeleton bone i. Used to place bone-attached dummies (aimed fireball muzzles) at the clip's real pose."""
    from scipy.spatial.transform import Rotation as R
    base = ROOT / "extracted/mhw/files/em" / em / variant
    if (em, variant) not in _POSE_SKEL:
        _POSE_SKEL[em, variant] = mhw_mod3.read(base / "mod" / f"{em}_{variant}.mod3", lods=())[0]
    skel = _POSE_SKEL[em, variant]
    binds = [bind_trs(b) for b in skel]
    mot = _lmt(em, variant, bank)[motion]
    tracks = {}
    for t in mot.tracks:
        tracks.setdefault(t.bone, {})[t.usage % 3] = t
    f = min(float(mot.frames), float(src_frame))
    rt = tracks.get(-1, {})
    rpos = mhw_lmt.sample(rt[1], f)[:3] if 1 in rt else np.zeros(3)
    q = nr_quat(tuple(mhw_lmt.sample(rt[0], f))) if 0 in rt else (0.0, 0.0, 0.0, 1.0)
    q0 = nr_quat(tuple(mhw_lmt.sample(rt[0], 0.0))) if 0 in rt else (0.0, 0.0, 0.0, 1.0)
    y0 = yaw_of(q0)
    qr = qmul((0.0, -math.sin(y0 / 2), 0.0, math.cos(y0 / 2)), q)
    y = yaw_of(qr)
    qr = qmul((0.0, -math.sin(y / 2), 0.0, math.cos(y / 2)), qr)

    def mat(t, q_, s=(1.0, 1.0, 1.0)):
        m = np.eye(4)
        m[:3, :3] = R.from_quat(q_).as_matrix() * np.array(s)
        m[:3, 3] = t
        return m
    world = [mat((0.0, nr_point(rpos)[1] + lift, 0.0), qr)]
    for b, (bt, bq, bs) in zip(skel, binds):
        tr = tracks.get(b.function, {}) if b.function >= 0 else {}
        t_ = mhw_lmt.sample(tr[1], f)[:3] if 1 in tr else bt
        q_ = tuple(mhw_lmt.sample(tr[0], f)) if 0 in tr else bq
        s_ = tuple(mhw_lmt.sample(tr[2], f)[:3]) if 2 in tr else bs
        local = mat(nr_point(t_), nr_quat(q_), tuple(float(abs(v)) for v in s_))
        world.append((world[b.parent + 1] if b.parent >= 0 else world[0]) @ local)
    return world


_LMT = {}


def _lmt(em, variant, bank):
    key = (em, variant, bank)
    if key not in _LMT:
        _LMT[key] = mhw_lmt.read(ROOT / "extracted/mhw/files/em" / em / variant / "mot" / f"{em}_{bank:02d}" / f"{em}_{bank:02d}.lmt")[1]
    return _LMT[key]


def convert(em, wanted, out_dir, variant="00", in_place=(), lift=None, travel=None, fin_idle=None):
    """in_place: (bank, motion) whose horizontal root travel is dropped (MHW turns in place: QUICK_TURN's root track holds
    20-30 m of travel the game does not apply). Every clip's root yaw goes to meta 'yaw_curve', never into the pose.
    lift: (bank, motion) -> metres added to the Master height: the flight altitude MHW holds outside the animation for
    motions it only plays airborne (mhw_turns.recorded_heights)."""
    lift = lift or {}
    travel = travel or {}  # (bank, motion) -> recorded [[frame, x, z], ...] replacing the LMT root travel (mhw_turns)
    base = ROOT / "extracted/mhw/files/em" / em / variant
    skel, _, _, _ = mhw_mod3.read(base / "mod" / f"{em}_{variant}.mod3", lods=())
    by_function = {b.function: b for b in skel if b.function >= 0}
    binds = [bind_trs(b) for b in skel]
    meta = {}
    (out_dir / "clips").mkdir(parents=True, exist_ok=True)
    for bank, motion in wanted:
        mot = _lmt(em, variant, bank).get(motion)
        if mot is None:
            print(f"bank {bank} motion {motion}: missing")
            continue
        tracks = {}
        for t in mot.tracks:
            tracks.setdefault(t.bone, {})[t.usage % 3] = t
        n = max(2, int(math.floor(mot.frames / SRC_FPS * FPS)) + 1)
        frames, root_motion, yaw_curve = [], [], []
        yaw0 = q0inv = None
        prev_yaw = 0.0
        place = (bank, motion) in in_place
        lift_v = lift.get((bank, motion), 0.0)
        last = None      # previous root position (start-heading frame) and its yaw
        acc = [0.0, 0.0]  # root motion accumulated in the turning frame
        for f in range(n):
            src = min(float(mot.frames), f * SRC_FPS / FPS)
            rt = tracks.get(-1, {})
            rpos = mhw_lmt.sample(rt[1], src)[:3] if 1 in rt else np.zeros(3)
            rrot = tuple(mhw_lmt.sample(rt[0], src)) if 0 in rt else (0.0, 0.0, 0.0, 1.0)
            q = nr_quat(rrot)
            if yaw0 is None:
                yaw0 = yaw_of(q)
                q0inv = (0.0, -math.sin(yaw0 / 2), 0.0, math.cos(yaw0 / 2))  # undo the start heading
            qr = qmul(q0inv, q)
            yaw = yaw_of(qr)
            yaw = prev_yaw + math.remainder(yaw - prev_yaw, 2 * math.pi)  # unwrapped (a 360 deg spin stays 6.28)
            prev_yaw = yaw
            yaw_curve.append(round(yaw, 5))
            qr = qmul((0.0, -math.sin(yaw / 2), 0.0, math.cos(yaw / 2)), qr)  # the pose keeps pitch / roll only
            px, pz = rotate_y(p_ := nr_point(rpos), -yaw0)  # travel in the start heading's frame
            if last is not None and not place:
                # the character's heading follows the root turn (controller), so each step is taken in the frame
                # turned by the yaw reached so far (midpoint of the step)
                dx, dz = rotate_y((px - last[0], 0.0, pz - last[1]), -(yaw + last[2]) / 2)
                acc[0] += dx
                acc[1] += dz
            last = (px, pz, yaw)
            if (bank, motion) in travel and not place:  # where MHW actually moved the monster (lab)
                tr = travel[(bank, motion)]
                f0 = tr[0][0]
                k = next((i for i, row in enumerate(tr) if row[0] - f0 >= src), len(tr) - 1)
                if k > 0 and tr[k][0] - f0 > src:
                    a_, b_ = tr[k - 1], tr[k]
                    u = (src - (a_[0] - f0)) / max(1e-6, b_[0] - a_[0])
                    acc = [a_[1] + (b_[1] - a_[1]) * u, a_[2] + (b_[2] - a_[2]) * u]
                else:
                    acc = [tr[k][1], tr[k][2]]
            root_motion.append([round(acc[0], 6), 0.0, round(acc[1], 6), 0.0])
            up = lift_at(lift, (bank, motion), f / max(1, n - 1))
            pose = [((0.0, p_[1] + up, 0.0), qr, (1.0, 1.0, 1.0))]  # Master: height (+ flight altitude) + pitch / roll
            for b, (bt, bq, bs) in zip(skel, binds):
                tr = tracks.get(b.function, {}) if b.function >= 0 else {}
                t = mhw_lmt.sample(tr[1], src)[:3] if 1 in tr else bt
                q = tuple(mhw_lmt.sample(tr[0], src)) if 0 in tr else bq
                s = tuple(mhw_lmt.sample(tr[2], src)[:3]) if 2 in tr else bs
                pose.append((nr_point(t), nr_quat(q), tuple(float(abs(v)) for v in s)))
            frames.append(pose)
        cid = clip_id(bank, motion)
        if em == "em100" and fin_idle is not None:
            import mhw_fins
            mhw_fins.bake(out_dir / "clips", cid, frames, root_motion, FPS, fin_idle)
        enc = encode_clip(frames, FPS, cid, em, root_motion=root_motion)
        enc["source_entry"] = f"{em}_{bank:02d}.lmt#{motion}"
        (out_dir / "clips" / f"{cid}.json").write_text(json.dumps(enc))
        dist = math.hypot(acc[0], acc[1])  # report only (net root travel in the turning frame)
        meta[str(cid)] = {"name": f"{em}_{bank:02d}_{motion:03d}", "bank": bank, "motion": motion, "duration": enc["duration"],
                          "source_frames": mot.frames, "loop": mot.loop_frame >= 0, "travel_m": round(dist, 3),
                          "turn_deg": round(math.degrees(yaw_curve[-1]), 1), "lift_m": lift_v, "events": [],
                          "root_xz": [[round(r[0], 4), round(r[2], 4)] for r in root_motion],
                          "travel_source": "lab" if (bank, motion) in travel and not place else "lmt"}
        if any(abs(v) > 1e-3 for v in yaw_curve):
            meta[str(cid)]["yaw_curve"] = {"step": round(1.0 / FPS, 6), "rad": yaw_curve}
    path = out_dir / "clips.json"
    old = json.loads(path.read_text()) if path.exists() else {}
    old.update(meta)
    path.write_text(json.dumps(old, indent=1))
    return meta


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("em", nargs="?", default="em002")
    ap.add_argument("--motions", default="0:1")
    a = ap.parse_args()
    wanted = [tuple(int(x) for x in m.split(":")) for m in a.motions.split(",")]
    meta = convert(a.em, wanted, ROOT / "extracted/mhw" / a.em)
    for k, v in meta.items():
        print(k, v)
