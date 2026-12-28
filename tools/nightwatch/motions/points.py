"""Where the shots leave: gun models' points (extracted/nightwatch/models_v2/gun_points.json) in the hands of our aiming poses.
    tools/.venv/Scripts/python.exe tools/nightwatch/motions/points.py   -> data/guns_v2/nightwatch_points.json
Metres (left, up, forward) from the player's feet; one entry per tube, in the order they are fired."""
import json
import numpy as np
import families
from rig import ROOT, V, solve
src = json.loads((ROOT / "extracted/nightwatch/models_v2/gun_points.json").read_text(encoding="utf-8"))["guns"]; C = {f: families.clips(f) for f in ("long", "pistol", "launcher")}; out = {}
for key, g in src.items():
    fam = "launcher" if g["launcher"] else "pistol" if g["one_handed"] else "long"; p = g["points"]; hold = {"launcher": families.SUP, "long": (0, .035, .28)}.get(fam)
    if hold and np.abs(np.array(p["support"]) - hold).max() > .005: raise SystemExit(f"{key}: support {p['support']}, the motions hold {hold}")
    out[key] = {}
    for name, role in (("stand", "aim"), ("prone", "prone_idle")):
        grip, G = solve(C[fam][role]["v"][0])[2]["gun"]; out[key][name] = [[round(float(x), 3) for x in (grip + G @ V(*q)) * np.array([1, 1, -1])] for q in p.get("tubes") or [p["muzzle"]]]
f = ROOT / "data/guns_v2/nightwatch_points.json"; f.write_text(json.dumps({"comment": "Written by tools/nightwatch/motions/points.py: where shots leave, (left, up, forward) metres from the feet while aiming.", "guns": out}, indent=1)); print(json.dumps(out))
