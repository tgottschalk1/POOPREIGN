"""Blade tracks of the generic MHW weapons for the DLL's slash trails (see mhw_gs_blade.py): base / tip of the right
piece, and of the left one for the Dual Blades. The tip is the converted model's own far end; the base is where MHW's
trail starts: the guard for blades, the head for the Hammer and the Hunting Horn.

    tools/.venv/Scripts/python.exe tools/weapons/mhw_weapon_blade.py <key|all>   -> mod/mhw_gs/blade_mhw_<key>.json
"""
import json
from pathlib import Path
import sys

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "tools/mhw"), str(ROOT / "tools/weapons")]
import mhw_hunter  # noqa: E402

KEYS = ["sns", "db", "ls", "hammer", "hh", "lance", "gl", "sa", "cb", "ig"]
BASE = {"hammer": 0.65, "hh": 0.5, "lance": 0.35, "gl": 0.35, "sa": 0.35, "ig": 0.3}  # share of the length, else 0.23


def reach(model, left):
    folder = ROOT / f"extracted/mhw/weapons/wp_a_{model:04d}"
    m = json.loads(((folder / "left" if left else folder) / "model.json").read_text())
    return -min(p[1] for x in m["meshes"] for p in x["positions"])   # MHW blade +Z = model -Y


def build(key):
    cfg = json.loads((ROOT / f"data/weapons/mhw_{key}.json").read_text(encoding="utf-8"))
    rt = mhw_hunter.Retarget(left=True)
    axis = mhw_hunter.Retarget.MOUNT @ mhw_hunter.Retarget.MODEL
    sides = []
    for bone, left in [("R_Weapon", False)] + ([("L_Weapon", True)] if key == "db" else []):
        z = reach(cfg["weapon"]["model"], left)
        sides.append((rt.dst_index[bone], axis @ np.array([0, 0, z * BASE.get(key, 0.23)]), axis @ np.array([0, 0, z]), z))
    roles = {}
    for role in cfg["attacks"]:
        spec = cfg["motions"][role]
        frames, _, _ = mhw_hunter.convert(rt, spec["bank"], spec["motion"], 0, float(spec.get("from", 0)))
        track = []
        for frame in frames:
            world = mhw_hunter.worlds(rt.dst, [mhw_hunter.mat(t, q, s) for t, q, s in frame])
            row = []
            for bone, base, tip, _ in sides:
                w = world[bone]
                row += [round(float(v), 3) for p in (base, tip) for v in w[:3, :3] @ p + w[:3, 3]]
            track.append(row)
        roles[role] = track
    out = ROOT / f"mod/mhw_gs/blade_mhw_{key}.json"
    out.write_text(json.dumps({"fps": mhw_hunter.FPS, "roles": roles}))
    print(key, len(roles), "attack roles, reach", [round(s[3], 2) for s in sides], "->", out.name)


if __name__ == "__main__":
    for k in KEYS if sys.argv[1] == "all" else sys.argv[1:]:
        build(k)
