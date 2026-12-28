"""Rest-pose centre and size of every damage zone of the HD2 units, for the controller's hit location.

  zone_geometry.py            print the table
  zone_geometry.py --stage    write "zone_geometry" into the staged hd2.json files (extracted/daybreak/invasions/root)

A zone's actors are joints of the unit's own skeleton (collision joints c_*, hashed ones "j<hash>"). Centre = mean of the
actors' bind positions in the model frame (forward -Z, right -X, metres), radius = the fitted capsule of a same-named
joint, else a share of the body height. A zone without any known joint keeps no geometry (the controller then uses its weight).
"""
import json
import math
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
STREAM = ROOT / "extracted/daybreak/invasions/root"
# Actors whose hash has no joint of that name. The Hulk's rear vent zone (armour 1, 3600 health): its collision
# hierarchy holds c_head, c_front and c_back only, so the back plate joint is taken (inferred, not decoded).
ALIAS = {"2b047266": "c_back"}


def read(p):
    return json.loads(Path(p).read_text(encoding="utf-8-sig"))


def mat(b):
    x, y, z, w = b["r"][:4]
    n = math.sqrt(x*x + y*y + z*z + w*w) or 1
    x, y, z, w = x/n, y/n, z/n, w/n
    s = b.get("s", [1, 1, 1])
    r = [[1-2*(y*y+z*z), 2*(x*y-z*w), 2*(x*z+y*w)], [2*(x*y+z*w), 1-2*(x*x+z*z), 2*(y*z-x*w)], [2*(x*z-y*w), 2*(y*z+x*w), 1-2*(x*x+y*y)]]
    return [[r[i][j]*s[j] for j in range(3)] + [b["t"][i]] for i in range(3)]


def mul(a, b):
    return [[sum(a[i][k]*b[k][j] for k in range(3)) + (a[i][3] if j == 3 else 0) for j in range(4)] for i in range(3)]


def geometry(unit, zones, model):
    skel = read(ROOT / "extracted/hd2" / unit / "skeleton.json")
    bones = skel["bones"] if isinstance(skel, dict) else skel
    world, at, kids = [], {}, {}
    for i, b in enumerate(bones):
        m = mat(b)
        world.append(mul(world[b["parent"]], m) if b["parent"] >= 0 else m)
        at.setdefault(b["name"], [world[-1][k][3] for k in range(3)])
    caps = {}
    works = sorted((ROOT / "extracted/hd2/build").glob(model + "-*/ragdoll_source.json"))
    if works:
        for b in read(works[-1])["bodies"]:
            caps[b["name"].replace("Ragdoll_", "", 1)] = b["radius"]
    height = max(p[1] for p in at.values())
    out = {}
    for i, z in enumerate(zones):
        names = [ALIAS.get(a, a) for a in z["actors"]]
        found = [n if n in at else "j" + n for n in names if n in at or "j" + n in at]
        if not found:
            continue
        pts = [at[n] for n in found]
        c = [sum(p[k] for p in pts) / len(pts) for k in range(3)]
        if c[1] < .1:  # tank plates, ship body: joints left at the origin carry no position
            continue
        spread = max(math.dist(c, p) for p in pts)
        rad = max([caps[n] for n in found if n in caps] or [height * .07])
        out[i] = {"at": [round(v, 3) for v in c], "radius": round(max(rad, min(spread, height * .25)), 3)}
    return out, height


def main():
    roster = read(ROOT / "data/hd2_roster.json")["units"]
    total = got = 0
    for base in sorted((ROOT / "bosses/Helldivers2").glob("*/hd2.json")):
        rel = base.relative_to(ROOT)
        src = STREAM / rel if (STREAM / rel).exists() else base
        d = read(src)
        zones = d["health"]["zones"]
        geo, height = geometry(d["unit"], zones, roster[d["unit"]]["dst"])
        total += len(zones)
        got += len(geo)
        print(f"{d['unit']:26} height {height:5.2f} zones {len(geo)}/{len(zones)}  " +
              "  ".join(f"{zones[i]['name'][:12]}@{g['at']} r{g['radius']}" for i, g in geo.items())[:700])
        if "--stage" in sys.argv:
            for i, z in enumerate(zones):
                z.pop("at", None), z.pop("radius", None)
                z.update(geo.get(i, {}))
            dest = STREAM / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_text(json.dumps(d, indent=1) + "\n", encoding="utf8")
    print(got, "of", total, "zones located")


if __name__ == "__main__":
    main()
