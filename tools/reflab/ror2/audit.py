"""Roster audit: what the original does (reference lab) vs what the Nightreign build contains.

    python tools/reflab/ror2/audit.py [keys...]        (default: every roster character)

Per character: RoR2 states observed in combat vs controller steps, effects / attached effects / projectiles / beams
seen in RoR2 vs converted (native) or still on the overlay, measured summons vs step summon effects, travel speed.
Writes data/reference/ror2/audit.json and prints one block per character with every gap marked "!".
"""
import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
REF = REPO / "data" / "reference" / "ror2"
GENERIC = ("GenericCharacterMain", "Idle", "FlyState", "SpawnState", "SkySpawnState", "Uninitialized", "DeathState",
           "GenericCharacterDeath", "HurtState", "StunState", "FrozenState", "ShockState", "LookBusy", "Combat", "Wander")


def folder_of(key):
    roster = json.loads((REPO / "data" / "ror2_roster.json").read_text(encoding="utf-8"))["models"]
    return REPO / "bosses" / "RiskOfRain2" / roster[key]["folder"], roster


def audit(key):
    ref_path = REF / f"{key}.json"
    folder, roster = folder_of(key)
    out = {"key": key, "gaps": [], "notes": []}
    if not ref_path.exists():
        out["gaps"].append("no reference capture")
        return out
    if not (folder / "ror2.json").exists():
        out["gaps"].append("not built")
        return out
    ref = json.loads(ref_path.read_text(encoding="utf-8"))
    cfg = json.loads((folder / "ror2.json").read_text(encoding="utf-8"))
    vfx = json.loads((folder / "vfx.json").read_text(encoding="utf-8")) if (folder / "vfx.json").exists() else {}
    steps = {st["state"]: st for sk in cfg["skills"].values() for st in sk["steps"]}
    seen = {n.split("/", 1)[1]: s for n, s in ref["states"].items() if not n.split("/", 1)[1].endswith(GENERIC)}
    out["ror2_states"] = sorted(seen)
    out["nr_steps"] = sorted(steps)
    for name, st in seen.items():
        if name not in steps and not any(name in s for s in steps):
            out["gaps"].append(f"state {name} (seen {st['count']}x in RoR2) has no controller step")
    # effects: every RoR2 effect / attached object / projectile / line should be native in the build
    vfx_events = [v for sk in cfg["skills"].values() for st in sk["steps"] for v in st.get("vfx", [])]
    native = {v.get("fx") for v in vfx_events if v.get("native")} | {v.get("ghost") for v in vfx_events if v.get("native")}
    overlay = [v for v in vfx_events if not v.get("native")]
    for v in overlay:
        out["gaps"].append(f"overlay placeholder: {v.get('type')} {v.get('fx') or v.get('ghost')}")
    for p in vfx.get("persistent", []):
        if not p.get("native"):
            out["gaps"].append(f"body effect {p.get('fx')} not native")
    for fx_name, n in ref.get("effects", {}).items():
        if fx_name not in native and not any(fx_name in str(v) for v in vfx_events):
            out["notes"].append(f"RoR2 effect {fx_name} ({n}x) not referenced by any step (may be impact / footstep)")
    for pname, p in ref.get("projectiles", {}).items():
        if not any(pname in json.dumps(st) for st in cfg["skills"].values()):
            out["notes"].append(f"projectile {pname} ({p['count']}x, {p['speed_median']} m/s) not named in the controller")
    for line, l in ref.get("lines", {}).items():
        base = line.replace("(Clone)", "").rsplit("_", 1)[0] if line.rsplit("_", 1)[-1].isdigit() else line.replace("(Clone)", "")
        if not any(base in json.dumps(v) for v in vfx_events):
            out["gaps"].append(f"line renderer {base} (aim laser / beam) not converted")
    # summons
    for name, st in seen.items():
        for master, info in (st.get("summons") or {}).items():
            have = [e for s in steps.values() for e in s.get("effects", []) if e.get("kind") == "summon"]
            want = next((f"ror2.{k}" for k, m in roster.items() if m["master"] == master), None)
            if not want:
                out["gaps"].append(f"{name} summons {master}: not in the roster")
            elif not any(e["id"] == want for e in have):
                out["gaps"].append(f"{name} summons {master} ({info['per_run']}/use) - controller does not")
    best = max(ref["scenarios"].values(), key=lambda s: s["movement"]["moving_fraction"])["movement"]
    out["notes"].append(f"RoR2 base speed {best['base_move_speed']}, plain locomotion {best.get('locomotion_speed_mean')}; "
                        f"Nightreign move_speed {cfg['move_speed']} (body scale {cfg.get('scale', {}).get('body')})")
    return out


def main():
    roster = json.loads((REPO / "data" / "ror2_roster.json").read_text(encoding="utf-8"))["models"]
    keys = sys.argv[1:] or list(roster)
    results = [audit(k) for k in keys]
    (REF / "audit.json").write_text(json.dumps(results, indent=1), encoding="utf-8")
    for r in results:
        print(f"\n== {r['key']}: {len(r['gaps'])} gap(s)")
        for g in r["gaps"]:
            print("  ! " + g)
        for n in r["notes"]:
            print("    " + n)


if __name__ == "__main__":
    main()
