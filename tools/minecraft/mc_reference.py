"""Measurements from Minecraft reference-lab recordings (extracted/minecraft/reference/<mob>_<script>.jsonl, written by
McRefLab running the game's own server) -> data/reference/minecraft/<mob>.json.

    tools/.venv/Scripts/python.exe tools/minecraft/mc_reference.py <mob> [--record]

--record first runs the lab scenarios for the mob (stand, kite, far; extra fields from data/minecraft_roster.json
"reference_fields"). Measured: travel speed (blocks/s) while moving, first target tick, every hit on the player
(damage, centre distance, tick), attack interval, swing length, player knockback velocity, goal timeline.
"""
import argparse
import json
import math
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from mc_env import OUT, ROOT  # noqa: E402
import mc_lab  # noqa: E402

REF = OUT / "reference"
DATA = ROOT / "data/reference/minecraft"


def load(mob, script):
    path = REF / f"{mob}_{script}.jsonl"
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()] if path.exists() else []


def horizontal(a, b):
    return math.hypot(a[0] - b[0], a[2] - b[2])


def analyse(rows):
    out = {"ticks": len(rows)}
    speeds, hits, goals, swings = [], [], [], []
    first_target = None
    swing_start = None
    for i, r in enumerate(rows):
        m = r["mob"]
        if not m:
            out["died_at"] = r["t"]
            break
        if m["target"] and first_target is None:
            first_target = r["t"]
        if i > 0 and rows[i - 1]["mob"]:
            d = horizontal(m["pos"], rows[i - 1]["mob"]["pos"])
            if d > 0.01:
                speeds.append(d * 20)
        if r["player"]["hp"] < 20:
            hits.append({"t": r["t"], "damage": round(20 - r["player"]["hp"], 2),
                         "distance": round(horizontal(m["pos"], r["player"]["pos"]), 3),
                         "knockback": r["player"]["vel"]})
        key = (tuple(m["goals"]), tuple(m["targets"]), m.get("aggressive"))
        if not goals or goals[-1]["state"] != list(key[:2]) or goals[-1]["aggressive"] != key[2]:
            goals.append({"t": r["t"], "state": [list(key[0]), list(key[1])], "aggressive": key[2]})
        if m["swing"] >= 0 and swing_start is None:
            swing_start = r["t"]
        elif m["swing"] < 0 and swing_start is not None:
            swings.append(r["t"] - swing_start)
            swing_start = None
    if speeds:
        speeds.sort()
        out["travel_bps_median"] = round(speeds[len(speeds) // 2], 3)
        out["travel_bps_max"] = round(speeds[-1], 3)
    out["first_target_tick"] = first_target
    out["hits"] = hits
    if len(hits) > 1:
        gaps = [b["t"] - a["t"] for a, b in zip(hits, hits[1:])]
        out["hit_interval_ticks"] = sorted(gaps)[len(gaps) // 2]
    out["swing_ticks"] = sorted(swings)[len(swings) // 2] if swings else None
    out["goal_timeline"] = goals[:40]
    return out


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("mob")
    p.add_argument("--record", action="store_true")
    p.add_argument("--scripts", default="stand:12,kite:12,far:15")
    a = p.parse_args()
    roster = json.loads((ROOT / "data/minecraft_roster.json").read_text())["mobs"]
    entity = next((c.get("entity_id") for k, c in roster.items() if k == a.mob), None) or a.mob
    fields = next((c.get("reference_fields") for k, c in roster.items() if k == a.mob), None)
    scripts = [s.split(":") for s in a.scripts.split(",")]
    if a.record:
        specs = [f"{entity}:{s}:{sec}" + (f":{','.join(fields)}" if fields else "") for s, sec in scripts]
        r = mc_lab.reflab(*specs)
        if r.returncode:
            print((r.stdout + r.stderr)[-3000:])
            raise SystemExit("reference lab failed")
    result = {"mob": a.mob, "entity": entity, "source": "McRefLab (Minecraft 26.3 dedicated server, superflat, Normal)",
              "scenarios": {s: analyse(load(entity, s)) for s, _ in scripts}}
    DATA.mkdir(parents=True, exist_ok=True)
    (DATA / f"{a.mob}.json").write_text(json.dumps(result, indent=1) + "\n")
    for s, r in result["scenarios"].items():
        print(f"{s}: speed {r.get('travel_bps_median')} b/s (max {r.get('travel_bps_max')}), target at {r['first_target_tick']}, "
              f"{len(r['hits'])} hits {[(h['t'], h['damage'], h['distance']) for h in r['hits'][:4]]}, interval {r.get('hit_interval_ticks')}, swing {r['swing_ticks']}")


if __name__ == "__main__":
    main()
