"""Builds the firearms of docs/GUNS_V2.md: meshes, textures, points, previews. Nothing live is touched.

    tools/.venv/Scripts/python.exe tools/nightwatch/models/build_guns.py [key ...] [--out <folder>] [--tex] [--no-preview]
Default folder extracted/nightwatch/models_v2: <key>/mesh.npz + points.json, textures/, previews/<key>.png, gun_points.json (all guns)."""
import json
from pathlib import Path
import sys
import time

import numpy as np

import guns
from guntex import build as sheets
from meshkit import finish
from preview import render, sheet_of
from PIL import Image

ROOT = Path(__file__).resolve().parents[3]
ONE_HANDED = {"ar_curfew", "ar_ironvow"}


def folder(argv, name="--out", default=ROOT / "extracted/nightwatch/models_v2"):
    return Path(argv[argv.index(name) + 1]) if name in argv else default


def load_sheets(d):
    return {n: {r: (Image.open(d / f"{n}_{r}.png") if (d / f"{n}_{r}.png").exists() else None) for r in "anme"} for n in {p.stem[:-2] for p in d.glob("*_a.png")}}


def points_file(out):
    doc = {"comment": "Written by tools/nightwatch/models/build_guns.py. Points in metres as (left, up, forward) from the right grip = R_Weapon, the frame of motions/rig.py. support = middle of the left hand on the gun "
           "(one-handed guns: the left hand cupped round the right one), muzzle = front of the barrel, feed = shell port / magazine / belt / breech, port = where cases leave, bolt = charging handle, bolt knob, slide or hammer, mag = middle of "
           "the magazine, butt = end of the stock, back = rear opening of a launcher, hinge = break or crane pin, lens = front of the scope. *_travel, *_radius, barrels_x are lengths in metres. Dummy ids in the part: muzzle 200 (and 100), feed 201, sight 202, support 203, butt 204.", "guns": {}}
    for k in guns.WEAPONS:
        f = out / k / "points.json"
        if f.exists():
            i = json.loads(f.read_text()); luf = lambda v: [round(-v[0], 4) + 0.0, round(v[1], 4), round(v[2], 4)]
            doc["guns"][k] = {"one_handed": k in ONE_HANDED, "launcher": k in ("nw_kilnmouth", "ar_kingsfall"), "triangles": i["triangles"], "length": round(i["max"][2] - i["min"][2], 3),
                              "points": {n: ([luf(q) for q in v] if isinstance(v, list) and isinstance(v[0], list) else luf(v)) for n, v in {**i["points"], **i["extra"]}.items() if isinstance(v, list)}, "lengths": {n: v for n, v in i["extra"].items() if not isinstance(v, list)}}
    (out / "gun_points.json").write_text(json.dumps(doc, indent=1))


def main():
    argv = sys.argv[1:]; out = folder(argv); keys = [a for a in argv if a in guns.WEAPONS] or list(guns.WEAPONS)
    td = out / "textures"; td.mkdir(parents=True, exist_ok=True); (out / "previews").mkdir(exist_ok=True)
    if "--tex" in argv or not list(td.glob("*_a.png")):
        for n, roles in sheets().items():
            for r, im in roles.items():
                if im is not None: im.save(td / f"{n}_{r}.png")
        print("textures ok", flush=True)
        if "--tex" in argv and not any(a in guns.WEAPONS for a in argv): return
    tex = load_sheets(td)
    for key in keys:
        t = time.time(); mesh, pts = guns.WEAPONS[key](); g = finish(mesh, 44); d = out / key; d.mkdir(exist_ok=True)
        np.savez_compressed(d / "mesh.npz", **{f"{m}.{k}": v for m, q in g.items() for k, v in q.items()}); p = np.concatenate([q["positions"] for q in g.values()])
        nt, nv = sum(len(q["triangles"]) for q in g.values()), len(p); named = ("muzzle", "feed", "sight", "support", "butt")
        (d / "points.json").write_text(json.dumps({"points": {k: pts[k] for k in named}, "extra": {k: v for k, v in pts.items() if k not in named}, "triangles": nt, "vertices": nv, "min": p.min(0).round(4).tolist(), "max": p.max(0).round(4).tolist()}, indent=1))
        assert np.isfinite(p).all(); print(f"{key}: {nt} triangles, {nv} vertices, {len(g)} materials {" ".join(sorted(g))}, {p.min(0).round(3)} .. {p.max(0).round(3)}", flush=True)
        if "--no-preview" not in argv:
            views = [dict(yaw=90, pitch=6), dict(yaw=-90, pitch=6), dict(yaw=48, pitch=16), dict(yaw=-140, pitch=20)]
            sheet_of([render(g, tex, (1000, 480), **v) for v in views]).save(out / "previews" / f"{key}.png")
        print(f"   {time.time() - t:.1f} s", flush=True)
    points_file(out)


if __name__ == "__main__":
    main()
