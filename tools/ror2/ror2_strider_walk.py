"""Voidling (MiniVoidRaidCrab) walk as a baked clip.

RoR2 walks the Voidling procedurally: mdlVoidRaidCrab carries a StriderLegController (6 feet planted in world space,
stabilityRadius 10, replantDuration 0.4, replantHeight 10) and an InverseKinematics component whose CCD chains bend
the skinned metal legs onto those feet. Its clips are poses only, so a straight conversion slides a frozen body
(owner 2026-12-13: "zero walking animation"). Nightreign has no runtime bone control, so the gait is baked:

  * alternating tripods (front.l + mid.r + back.l, then the others), each foot planted in world space while it is
    down (it slides backwards in body space at the travel speed) and swung forward in a sine arc (replantHeight) over
    replantDuration;
  * per leg a 2-segment IK: thigh (with its rigid calf) from the hip to the foot joint, foot (with its rigid toe) from
    the foot joint to the tip on the ground (the IKLegTarget rest point); the knee stays in the rest bend plane;
  * a light body bob twice per cycle.

Distances are designed in RoR2 metres (cfg) and scaled by unit (Nightreign metres per RoR2 metre). Forward is -Z.
Returns {name: (frames [per frame {bone index: world 4x4}], root motion samples or None, markers)} like ror2_worm.
"""
import math

import numpy as np

from ror2_worm import _rotation_between

LEGS = [("frontLeg", "l"), ("midLeg", "r"), ("backLeg", "l"), ("frontLeg", "r"), ("midLeg", "l"), ("backLeg", "r")]


def _ik(root, joint0, tip0, target):
    """Two rigid segments root->joint (a) and joint->tip (b): rotations R1 (about root) and R2 (about the new joint)
    so the tip reaches target, keeping the knee on the rest side of the root->tip line."""
    a = float(np.linalg.norm(joint0 - root))
    b = float(np.linalg.norm(tip0 - joint0))
    to = target - root
    d = float(np.clip(np.linalg.norm(to), abs(a - b) + 1e-3, a + b - 1e-3))
    n = to / (np.linalg.norm(to) or 1.0)
    rest_line = tip0 - root
    rest_line = rest_line / (np.linalg.norm(rest_line) or 1.0)
    pole = (joint0 - root) - np.dot(joint0 - root, rest_line) * rest_line
    pole = pole - np.dot(pole, n) * n
    pole = pole / (np.linalg.norm(pole) or 1.0)
    x = (a * a - b * b + d * d) / (2 * d)
    y = math.sqrt(max(a * a - x * x, 0.0))
    knee = root + n * x + pole * y
    r1 = _rotation_between(joint0 - root, knee - root)
    tip1 = knee + r1 @ (tip0 - joint0)
    r2 = _rotation_between(tip1 - knee, root + n * d - knee)
    return knee, r1, r2


def synth(rest_world, names, fps=30, cfg=None, unit=1.0):
    cfg = cfg or {}
    speed = float(cfg.get("speed", 20.0)) * unit          # body travel, m/s
    stride = float(cfg.get("stride", 16.0)) * unit        # how far a planted foot slides back in body space
    swing = float(cfg.get("swing", 0.4))                  # RoR2 replantDuration
    lift = float(cfg.get("lift", 10.0)) * unit * float(cfg.get("lift_scale", 0.6))  # replantHeight (softened)
    bob = float(cfg.get("bob", 0.35)) * unit
    stance = stride / speed
    period = stance + swing
    idx = {n: i for i, n in enumerate(names)}
    root_bone = idx.get("ROOT")
    legs = []
    for g, s in LEGS:
        th, ft = idx.get(f"{g}.thigh.{s}"), idx.get(f"{g}.foot.{s}")
        tgt = idx.get(f"{g}.IKLegTarget.{s}")
        if th is None or ft is None or tgt is None:
            raise KeyError(f"strider walk: leg bones of {g}.{s} missing")
        legs.append({"thigh": th, "foot": ft, "tip0": rest_world[tgt][:3, 3].copy(),
                     "root0": rest_world[th][:3, 3].copy(), "joint0": rest_world[ft][:3, 3].copy()})
    fwd = np.array([0.0, 0.0, -1.0])

    def foot_offset(phase):
        """Body-space offset of a foot from its rest point along forward, and its height, at cycle phase 0..1
        (0 = touch-down at the front of the stride)."""
        t = phase * period
        if t < stance:
            u = t / stance
            return stride * (0.5 - u), 0.0
        u = (t - stance) / swing
        e = 0.5 - 0.5 * math.cos(math.pi * u)
        return stride * (-0.5 + e), lift * math.sin(math.pi * u)

    def pose(t, moving):
        world = {}
        ph = (t / period) % 1.0
        dy = -bob * abs(math.sin(2 * math.pi * ph)) if moving else -0.5 * bob * (0.5 - 0.5 * math.cos(2 * math.pi * ph))
        lift_v = np.array([0.0, dy, 0.0])
        if root_bone is not None:
            m = rest_world[root_bone].copy()
            m[:3, 3] += lift_v
            world[root_bone] = m
        for k, leg in enumerate(legs):
            group = k // 3  # tripods half a cycle apart
            if moving:
                along, up = foot_offset((ph + 0.5 * group) % 1.0)
            else:
                along, up = 0.0, 0.0
            target = leg["tip0"] + fwd * along + np.array([0.0, up, 0.0])
            root = leg["root0"] + lift_v
            joint0 = leg["joint0"] + lift_v
            tip0 = leg["tip0"] + lift_v
            knee, r1, r2 = _ik(root, joint0, tip0, target)
            mt = rest_world[leg["thigh"]].copy()
            mt[:3, :3] = r1 @ mt[:3, :3]
            mt[:3, 3] = root
            world[leg["thigh"]] = mt
            mf = rest_world[leg["foot"]].copy()
            mf[:3, :3] = r2 @ r1 @ mf[:3, :3]
            mf[:3, 3] = knee
            world[leg["foot"]] = mf
        return world

    n = int(round(period * fps)) + 1
    frames, root_m = [], []
    for f in range(n):
        t = f / fps * (period / ((n - 1) / fps))  # exactly one period over the clip
        frames.append(pose(t, True))
        root_m.append([0.0, 0.0, -speed * t, 0.0])
    return {"StriderWalk": (frames, root_m, {"period": period, "speed": speed})}
