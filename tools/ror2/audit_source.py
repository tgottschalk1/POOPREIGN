"""Source against ours for every RoR2 body: AI drivers (order, bands, gates) and hit volumes (blast / projectile numbers).
    tools/.venv/Scripts/python.exe tools/ror2/audit_source.py [--drivers] [--hits] [--worst] [key...]
Ours is bosses/RiskOfRain2/<folder>/ror2.json (or --root <bosses dir>); source is extracted/ror2/<key>/gameplay.json.
World-sized numbers (blast, projectile radius, lifetime) should match 1:1, speeds by scale.speed (0.64)."""
import argparse
import json
import math
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SLOT = {-1: "", 0: "primary", 1: "secondary", 2: "utility", 3: "special"}
MOVE = {0: "stop", 1: "chase", 2: "strafe", 3: "flee"}
PLAYER = 0.5


def num(v):
    try:
        v = float(v)
    except (TypeError, ValueError):
        return None
    return v if math.isfinite(v) and abs(v) < 1e30 else None


def drivers(key, g, r):
    """[(severity, text)]: ours is matched by name and occurrence, as unnamed drivers share an empty name."""
    out, used = [], set()
    rs = g["capsule"]["radius"] + PLAYER
    for d in g["ai"]:
        name, slot = d["customName"] or "", SLOT[d["skillSlot"]]
        i = next((i for i, o in enumerate(r["drivers"]) if i not in used and o["name"] == name and o["skill"] == slot), None)
        label = f"{name or '(unnamed)'}[{slot or '-'}]"
        if i is None:
            out.append((3, f"{label}: dropped"))
            continue
        used.add(i)
        o = r["drivers"][i]
        for ours, field, what in (("los", "selectionRequiresTargetLoS", "selection LoS"), ("fire_los", "activationRequiresTargetLoS", "activation LoS"),
                                  ("aim_confirm", "activationRequiresAimConfirmation", "aim confirmation")):
            if bool(d.get(field)) != bool(o.get(ours)):
                out.append((2, f"{label}: {what} source {bool(d.get(field))} ours {bool(o.get(ours))}"))
        top = num(d["maxDistance"])
        if top and o["max_gap"] < 1e8:
            want = max(0.0, top - rs)
            if o["max_gap"] < 0.8 * want:
                out.append((1, f"{label}: max gap source {want:.1f} ours {o['max_gap']:.1f}"))
        if MOVE.get(d["movementType"]) != o["move"]:
            out.append((2, f"{label}: move source {MOVE.get(d['movementType'])} ours {o['move']}"))
        if abs((num(d["moveInputScale"]) or 1) - o["move_scale"]) > .02:
            out.append((1, f"{label}: move scale source {d['moveInputScale']:.2f} ours {o['move_scale']:.2f}"))
        for ours, field, none in (("max_hp", "maxUserHealthFraction", 2.0), ("min_hp", "minUserHealthFraction", -1.0)):
            v = num(d[field])
            if abs((none if v is None else v) - o[ours]) > .01:
                out.append((2, f"{label}: {ours} source {v} ours {o[ours]}"))
    for i, o in enumerate(r["drivers"]):
        if i not in used:
            out.append((2, f"{o['name']}[{o['skill']}]: not a source driver"))
    return out


def short(state):
    return state.rsplit(".", 1)[-1]


def hits(key, g, r):
    """Rows (skill, state, kind, what, source, ours). Source numbers: the state's own config and its projectile prefab."""
    rows, seen = [], set()
    cfg = {}
    for name, f in g["configs"].items():
        cfg.setdefault(short(name), []).append(f)
    for sname, skill in r["skills"].items():
        for st in skill["steps"]:
            f = {}
            for c in cfg.get(st["state"], []):
                f.update(c)
            prefabs = [v["object"] for v in f.values() if isinstance(v, dict) and v.get("object") in g["projectiles"]]
            for h in st.get("hits") or []:
                k = (st["state"], h["kind"], h.get("speed"), h.get("radius"), h.get("blast"))
                if k in seen:
                    continue
                seen.add(k)
                if h["kind"] == "blast":
                    src = {a: num(b) for a, b in f.items() if "radius" in a.lower() and num(b)}
                    rows.append((sname, st["state"], "blast", "radius", src or None, h["radius"]))
                elif h["kind"] == "hitscan":
                    src = {a: num(b) for a, b in f.items() if ("radius" in a.lower() or "spread" in a.lower() or "maxdistance" in a.lower()) and num(b)}
                    rows.append((sname, st["state"], "hitscan", "radius/blast/spread/range", src or None,
                                 (h.get("radius"), h.get("blast"), h.get("spread"), h.get("range"))))
                elif h["kind"] == "projectile":
                    for p in prefabs[:1]:
                        c = g["projectiles"][p]
                        simple, boom = c.get("ProjectileSimple") or {}, c.get("ProjectileImpactExplosion") or {}
                        ball = (c.get("SphereCollider") or {}).get("radius")
                        rows.append((sname, st["state"], "projectile", f"{p} speed/life/collider/blast",
                                     tuple(None if v is None else round(v, 2) for v in
                                           (num(simple.get("desiredForwardSpeed")), num(simple.get("lifetime")), num(ball), num(boom.get("blastRadius")))),
                                     (h.get("speed"), h.get("life"), h.get("radius"), h.get("blast"))))
                    if not prefabs:
                        rows.append((sname, st["state"], "projectile", "no prefab named by the state", None,
                                     (h.get("speed"), h.get("life"), h.get("radius"), h.get("blast"))))
    return rows


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("keys", nargs="*")
    ap.add_argument("--drivers", action="store_true")
    ap.add_argument("--hits", action="store_true")
    ap.add_argument("--worst", action="store_true", help="one line per body")
    ap.add_argument("--root", type=Path, default=ROOT / "bosses")
    a = ap.parse_args()
    roster = json.loads((ROOT / "data/ror2_roster.json").read_text(encoding="utf-8"))["models"]
    total = 0
    for key in a.keys or roster:
        path = a.root / "RiskOfRain2" / roster[key]["folder"] / "ror2.json"
        if not path.exists():
            continue
        g = json.loads((ROOT / "extracted/ror2" / key / "gameplay.json").read_text(encoding="utf-8"))
        r = json.loads(path.read_text(encoding="utf-8-sig"))
        ds = drivers(key, g, r)
        total += len(ds)
        if a.worst:
            print(f"{key:18} driver differences {len(ds):3}  weighted {sum(w for w, _ in ds):3}")
            continue
        print(f"## {key}")
        if a.drivers or not a.hits:
            for w, t in sorted(ds, key=lambda x: -x[0]):
                print(f"  {'!' * w:3} {t}")
        if a.hits:
            for s, st, kind, what, src, ours in hits(key, g, r):
                print(f"  {s}.{st} {kind} {what}: source {src} | ours {ours}")
    print("total driver differences", total)


if __name__ == "__main__":
    main()
