"""Blade tracks of the MHW Great Sword clips for the DLL's MHW-mode effects (slash trails, charge glints).

The player has no dummy-poly lookup in the DLL, so the sword's base / tip are baked per role from the same retarget
the clips come from (tools/mhw/mhw_hunter.py): c0000's R_Weapon (driven by MHW's weapon bone), through Nightreign's weapon mount
(body dummy 20) and the model's axes, base 45 cm / tip 194 cm along the MHW blade (x scale). Points are in the character frame (no root travel / yaw; Nightreign
characters face -Z), 30 fps, metres. Output mod/mhw_gs/blade.json {"fps": 30, "roles": {role: [[bx,by,bz,tx,ty,tz]...]}}.

    tools/.venv/Scripts/python.exe tools/weapons/mhw_gs_blade.py
"""
import json
from pathlib import Path
import sys

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools/mhw"))
import mhw_hunter  # noqa: E402

DATA = ROOT / "data/weapons/mhw_greatsword.json"
OUT = ROOT / "mod/mhw_gs/blade.json"


def model_args():
    args = json.loads(DATA.read_text(encoding="utf-8"))["weapon"]["model_source"]["args"].split()
    get = lambda k, d: float(args[args.index(k) + 1]) if k in args else d  # noqa: E731
    return get("--scale", 1.0), get("--capsule", 200.0)


def main():
    """Blade base / tip per role from the retarget's R_Weapon (which follows MHW's weapon bone since 2026-11-29):
    point = R_Weapon @ mount (dummy 20) @ model axes (to_nr) @ MHW model point (cm, blade along +Z) x scale."""
    cfg = json.loads(DATA.read_text(encoding="utf-8"))
    scale, _ = model_args()
    rt = mhw_hunter.Retarget()
    weapon = rt.dst_index["R_Weapon"]
    axis = mhw_hunter.Retarget.MOUNT @ mhw_hunter.Retarget.MODEL
    base_pt = axis @ np.array([0.0, 0.0, 45.0 * 0.01 * scale])     # where the blade leaves the guard
    tip_pt = axis @ np.array([0.0, 0.0, 194.0 * 0.01 * scale])     # the tip (bs_two001 z max 194 cm)
    roles = {}
    for role, raw in cfg["motions"].items():
        spec = raw if isinstance(raw, dict) else {"bank": raw[0], "motion": raw[1]}
        if spec["bank"] != "wp00":
            continue
        frames, _, meta = mhw_hunter.convert(rt, spec["bank"], spec["motion"], 0, float(spec.get("from", 0)))
        track = []
        for frame in frames:
            world = mhw_hunter.worlds(rt.dst, [mhw_hunter.mat(t, q, s) for t, q, s in frame])
            w = world[weapon]
            b = w[:3, :3] @ base_pt + w[:3, 3]
            t = w[:3, :3] @ tip_pt + w[:3, 3]
            track.append([round(float(v), 3) for v in (*b, *t)])
        roles[role] = track
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps({"fps": mhw_hunter.FPS, "roles": roles}))
    print(len(roles), "roles ->", OUT)


if __name__ == "__main__":
    main()
