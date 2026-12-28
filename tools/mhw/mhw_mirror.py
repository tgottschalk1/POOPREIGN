"""MHW's mirrored motions. An LMT motion whose header byte 67 has bit 0 set shares its left twin's data and is played mirrored
(x -> -x, left and right bones swapped): Bazelgeuse 8:20 / 8:23 share one data block and the lab recorded opposite turns.
mhw_lmt.read applies this to monster banks, so every tool sees the motion as MHW plays it."""
from functools import lru_cache
from pathlib import Path
import re

import numpy as np

M = np.diag([-1.0, 1.0, 1.0, 1.0])


@lru_cache(None)
def pairs(mod3):
    """{bone function: function of its mirror bone}, matched down the skeleton from the root by mirrored bind position."""
    from scipy.optimize import linear_sum_assignment
    import mhw_mod3
    skel, *_ = mhw_mod3.read(Path(mod3), lods=())
    kids = {}
    for i, b in enumerate(skel):
        kids.setdefault(b.parent, []).append(i)
    world = {}
    for i, b in enumerate(skel):
        loc = np.array(b.local)  # row vectors
        world[i] = loc @ world[b.parent] if b.parent >= 0 else loc
    out, worst = {}, 0.0

    def depth(i):
        return 1 + max([depth(c) for c in kids.get(i, [])], default=0)

    def match(a_list, b_list):
        nonlocal worst
        if not a_list or not b_list:
            return
        cost = np.array([[np.linalg.norm((world[a] @ M)[3, :3] - world[b][3, :3]) + 5 * abs(depth(a) - depth(b))
                          + 0.01 * abs(a_list.index(a) - b_list.index(b)) for b in b_list] for a in a_list])
        for r, c in zip(*linear_sum_assignment(cost)):
            a, b = a_list[r], b_list[c]
            out[a] = b
            worst = max(worst, float(np.abs(M @ world[a] @ M - world[b])[:3, :3].max()))
            match(kids.get(a, []), kids.get(b, []))
    match(kids.get(-1, []), kids.get(-1, []))
    return {skel[a].function: skel[b].function for a, b in out.items() if skel[a].function >= 0}, worst


def model_of(lmt_path):
    m = re.search(r"[\\/](em\d+)[\\/](\d\d)[\\/]mot[\\/]", str(lmt_path))
    if not m:
        return None
    p = Path(str(lmt_path)[:m.end(2)]) / "mod" / f"{m.group(1)}_{m.group(2)}.mod3"
    return p if p.exists() else None


def mirrored(motion):
    return bool((motion.flags >> 8) & 1)


def apply(motions, lmt_path):
    todo = [m for m in motions.values() if mirrored(m)]
    mod3 = model_of(lmt_path) if todo else None
    if mod3 is None:
        return
    swap = pairs(str(mod3))[0]

    def flip(usage, v):
        if usage % 3 == 0:
            return (v[0], -v[1], -v[2], v[3])
        return (-v[0], v[1], v[2], v[3]) if usage % 3 == 1 else tuple(v)
    for m in todo:
        for t in m.tracks:
            t.bone = swap.get(t.bone, t.bone)
            t.basis = flip(t.usage, tuple(t.basis))
            t.keys = [(f, flip(t.usage, v)) for f, v in t.keys]
        m.end_translation = flip(1, tuple(m.end_translation))
        m.end_rotation = flip(0, tuple(m.end_rotation))
