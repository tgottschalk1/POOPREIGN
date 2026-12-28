"""inspect_skills.py <key>...: AISkillDrivers, skill slots and analysed entity-state chains of an extracted RoR2
character (for reviewing attack overrides in data/ror2_roster.json)."""
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import ror2_states  # noqa: E402


def fmt(v):
    return "inf" if v in (float("inf"), float("-inf")) or (isinstance(v, float) and abs(v) > 1e30) else round(v, 2)


for key in sys.argv[1:]:
    src = Path("extracted/ror2") / key
    g = json.loads((src / "gameplay.json").read_text())
    c = json.loads((src / "controller.json").read_text())
    print(f"===== {key} stats {g['stats']}")
    for d in g["ai"]:
        print(f"  driver {d['customName']!r} slot {d['skillSlot']} dist {fmt(d['minDistance'])}-{fmt(d['maxDistance'])} "
              f"hp {fmt(d['minUserHealthFraction'])}-{fmt(d['maxUserHealthFraction'])} move {d['movementType']}")
    for sk in g["skills"]:
        for sd in sk["defs"][:1]:
            print(f"  skill {sk['family']}: {sd['state']} cd {sd['cooldown']}")
            if not sd["state"]:
                continue
            for st in ror2_states.analyze(sd["state"], g["configs"])["steps"]:
                nums = {k: v for k, v in st["fields"].items() if isinstance(v, (int, float)) and k != "attackSpeedStat"}
                objs = {k: v["object"] for k, v in st["fields"].items() if isinstance(v, dict) and v.get("object")}
                print(f"     {st['state'].rsplit('.', 1)[-1]} anims {st['anims']} kind {st['kind']}/{st['fire_in']} hit {st['hit_params']} "
                      f"muzzles {st['muzzles'][:4]} next {[n.rsplit('.', 1)[-1] for n in st['next']]}")
                print(f"        {nums} {objs}")
    print("  layers:", [(L["name"], [s["name"] for s in L["states"]]) for L in c["layers"] if L["name"] not in ("AimPitch", "AimYaw", "Flinch", "Impact")])
    print("  projectiles:", {k: {kk: {x: y for x, y in vv.items() if x in ("desiredForwardSpeed", "lifetime", "blastRadius", "maxVelocity")} for kk, vv in v.items()
                                  if kk in ("ProjectileSimple", "ProjectileImpactExplosion", "ProjectileExplosion")} for k, v in g["projectiles"].items()})
