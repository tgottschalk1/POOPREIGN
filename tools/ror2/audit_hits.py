"""Summary of the RoR2 hit runtime per character (ror2.json step "hits", builder source_attacks): what each skill step
fires, with warnings for gaps (melee without boxes, projectiles without a ghost, steps with effects but no hits).
    tools/.venv/Scripts/python.exe tools/ror2/audit_hits.py [key...]"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def main(keys):
    roster = json.loads((ROOT / "data/ror2_roster.json").read_text())["models"]
    for key in keys or list(roster):
        cfg = roster[key]
        path = ROOT / "bosses/RiskOfRain2" / cfg["folder"] / "ror2.json"
        if not path.exists():
            print(f"{key}: no ror2.json")
            continue
        r = json.loads(path.read_text())
        print(f"{key} motor={r.get('motor')} accel={r.get('acceleration')} aim={r.get('aim')}")
        for name, skill in r["skills"].items():
            for st in skill["steps"]:
                hits = st.get("hits")
                if hits is None:
                    print(f"  {name}.{st['state']}: (no hit runtime)")
                    continue
                parts = []
                for h in hits:
                    k = h["kind"]
                    if k == "melee":
                        parts.append(f"melee@{h['t']}-{h['end']} boxes={len(h['boxes'])}" + (" WARN-nobox" if not h["boxes"] else ""))
                    elif k == "blast":
                        parts.append(f"blast@{h['t']} r={h['radius']}{' at_target' if h.get('at_target') else ''}")
                    elif k == "beam":
                        parts.append(f"beam@{h['t']}-{h['end']} r={h['radius']}")
                    else:
                        extra = [f"{x}={h[x]}" for x in ("count", "spread", "homing", "blast", "lob", "gravity", "fuse", "interval", "radius")
                                 if h.get(x) not in (None, 0, 0.0, 1, False, "")]
                        warn = " WARN-noghost" if k == "projectile" and not h.get("ghost") else ""
                        parts.append(f"{k}@{h['t']} v={h.get('speed')} {' '.join(extra)}{warn}")
                fx = [v["type"] for v in st.get("vfx", [])]
                warn = " WARN-no-hits" if not hits and any(t in ("projectile", "tracer", "blast") for t in fx) else ""
                print(f"  {name}.{st['state']}: {len(hits)} hits {parts[:4]}{' ...' if len(parts) > 4 else ''}{warn}")


if __name__ == "__main__":
    main(sys.argv[1:])
