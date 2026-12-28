"""Builds the Nightwatch meshes, textures and previews.

    tools/.venv/Scripts/python.exe tools/nightwatch/models/build.py [key ...] [--no-preview]
Writes extracted/nightwatch/models/<key>/mesh.npz + points.json, extracted/nightwatch/models/textures/*.png and
assets/nightwatch/models/<key>.png."""
import json
from pathlib import Path
import sys
import time

import numpy as np

import designs
from meshkit import finish
from preview import render, sheet_of
import textures

ROOT = Path(__file__).resolve().parents[3]
OUT, ASSETS = ROOT / "extracted/nightwatch/models", ROOT / "assets/nightwatch/models"


def main():
    keys = [a for a in sys.argv[1:] if not a.startswith("--")]
    tex = textures.build()
    (OUT / "textures").mkdir(parents=True, exist_ok=True)
    ASSETS.mkdir(parents=True, exist_ok=True)
    for name, roles in tex.items():
        for r, im in roles.items():
            if im is not None:
                im.save(OUT / "textures" / f"{name}_{r}.png")
    for key, fn in {**designs.WEAPONS, **designs.PROPS}.items():
        if keys and key not in keys:
            continue
        t = time.time()
        mesh, points = fn()
        groups = finish(mesh)
        d = OUT / key
        d.mkdir(exist_ok=True)
        np.savez_compressed(d / "mesh.npz", **{f"{m}.{k}": v for m, g in groups.items() for k, v in g.items()})
        p = np.concatenate([g["positions"] for g in groups.values()])
        nt, nv = sum(len(g["triangles"]) for g in groups.values()), len(p)
        (d / "points.json").write_text(json.dumps({"points": points, "triangles": nt, "vertices": nv, "min": p.min(0).round(4).tolist(), "max": p.max(0).round(4).tolist()}, indent=1))
        print(f"{key}: {nt} triangles, {nv} vertices, materials {sorted(groups)}, {p.min(0).round(3)} .. {p.max(0).round(3)}", flush=True)
        if "--no-preview" not in sys.argv:
            if key in designs.WEAPONS:
                views = [dict(yaw=-90, pitch=8), dict(yaw=-52, pitch=16), dict(yaw=-128, pitch=14), dict(yaw=90, pitch=8)]
                size = (1000, 480)
            else:
                views, size = [dict(yaw=20, pitch=8), dict(yaw=65, pitch=30)], (700, 900)
            sheet_of([render(groups, tex, size, **v) for v in views]).save(ASSETS / f"{key}.png")
        print(f"   {time.time() - t:.1f} s", flush=True)


if __name__ == "__main__":
    main()
