"""Layered gun clips. MHW plays shots and reloads (wp12 / wp13 motions 80-128, 235-255) on the upper body only, over the
stance or the aimed walk. Nightreign Event states play one full-body clip, so the two layers are merged here:
pelvis + legs + root travel from the lower motion, spine and everything above it from the upper motion.

    tools/.venv/Scripts/python.exe tools/weapons/mhw_bowgun_clips.py wp13 122 15 <out folder>   # preview sheet
"""
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "tools/weapons"), str(ROOT / "tools/mhw")]
import mhw_hunter  # noqa: E402

LOWER_ROOTS = ("Pelvis",)


def lower_bones(rt):
    """indices of the pelvis and all bones below it"""
    out = set()
    for i, b in enumerate(rt.dst):
        if b["name"] in LOWER_ROOTS or b["parent"] in out:
            out.add(i)
    spine = rt.dst_index["Spine"]
    if spine in out:
        raise ValueError("Spine hangs below Pelvis in this skeleton: the layers cannot be split by subtree")
    return out


def layered(rt, bank, upper, lower, anim_id, start=0.0, lower_start=0.0):
    """(frames, root_motion, meta) like mhw_hunter.convert. The lower motion loops when it is shorter."""
    up, _, meta = mhw_hunter.convert(rt, bank, upper, anim_id, start)
    lo, lo_root, _ = mhw_hunter.convert(rt, bank, lower, anim_id, lower_start)
    legs, spine = lower_bones(rt), rt.dst_index["Spine"]
    span = max(1, len(lo) - 1)  # the last frame of a loop repeats its first one
    step = [b - a for a, b in zip(lo_root[0], lo_root[-1])]
    frames, root = [], []
    for k, u in enumerate(up):
        turn, j = divmod(k, span)
        low = lo[j]
        f = [low[i] if i in legs else u[i] for i in range(len(u))]
        f[spine] = (low[spine][0], *u[spine][1:])  # the spine rides on the pelvis of the lower layer
        frames.append(type(u)(f) if isinstance(u, tuple) else f)
        root.append([a + turn * s for a, s in zip(lo_root[j], step)])
    meta = {**meta, "lower": lower, "travel": root[-1][:3], "yaw_total": root[-1][3]}
    return frames, root, meta


if __name__ == "__main__":
    import weapon_mhw
    bank, upper, lower, out = sys.argv[1], int(sys.argv[2]), int(sys.argv[3]), Path(sys.argv[4])
    rt = weapon_mhw.retarget(bank)
    frames, root, meta = layered(rt, bank, upper, lower, 0)
    out.mkdir(parents=True, exist_ok=True)
    mhw_hunter.preview(rt, frames, out / f"{bank}_{upper:03d}_over_{lower:03d}.png")
    print(meta)
