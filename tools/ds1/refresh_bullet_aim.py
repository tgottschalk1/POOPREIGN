"""Make every moving DS1 expansion bullet (roster specs c9520-c9549) aim at the player without a lock-on.

    tools/.venv/Scripts/python.exe tools/ds1/refresh_bullet_aim.py [--dry] [c95xx ...]

Owner 2026-12-08: Gwyndolin "magic misses a lot", Man-Serpent Mage "magic misses", Pinwheel "misses a lot", Sanctuary
Guardian "magic attacks miss alot", Seath "magic doesn't work". The DS1 projectile converter's aim was opt-in and only
set the bullet's target search (autoSearchNPCThinkID): without isEnableAutoHoming and a no-lock target range the
search row is never used for a DLL-driven NPC (nothing is locked on), so the shots left along the muzzle. Same rule as
build_ds3_enemy.aim_bullets (generic branch): search + auto homing on every moving bullet; a straight single shot
with no source homing turns hard early (>= 40 m/s: 2400 deg/s until 0.3 m, >= 8 m/s: 900 deg/s until 3 m), fans
correct pitch only, source homing rates are kept. Child bullets (HitBulletID / intervalCreateBulletId targets) and
stationary blasts keep their own behaviour. Param-only: rebuild the regulation afterwards.
"""
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SPECS = ROOT / "extracted/sekiro/roster_specs"
SEARCH = 69990101
# Owner rated these "good" 2026-12-08 (Kalameet breath sweeps, Four Kings): left as they are unless named explicitly.
SKIP = {"c9523", "c9527"}


def load(p):
    return json.loads(re.sub(r"^\s*//.*$", "", p.read_text(encoding="utf-8"), flags=re.M))


def aim(rows):
    bullets = [r for r in rows if r["param"] == "Bullet"]
    children = {r["set"].get(k) for r in bullets for k in ("HitBulletID", "intervalCreateBulletId") if r["set"].get(k, -1) > 0}
    changed = []
    for r in bullets:
        b = r["set"]
        speed = max(b.get("initVellocity", 0), b.get("maxVellocity", 0))
        if r["id"] in children or (speed <= 0.5 and not b.get("homingAngle", 0)):
            continue
        before = dict(b)
        b["autoSearchNPCThinkID"] = SEARCH
        b["isEnableAutoHoming"] = 1
        b["nolockTargetDist"] = 150.0
        b.setdefault("lockShootLimitAng", 90)
        fan = b.get("numShoot", 1) > 1 or b.get("shootAngleInterval") or b.get("shootAngleXInterval")
        if not b.get("homingAngle"):
            b["homingAngle"] = 90 if fan else 360
            b["hormingStopRange"] = max(b.get("hormingStopRange", 0), 2.5)
        if speed >= 8:
            if fan:
                if not b.get("shootAngleXInterval"):
                    b["homingAngleX"] = 900
            elif b["homingAngle"] <= 360:
                fast = speed >= 40
                b["homingAngle"] = max(b["homingAngle"], 2400 if fast else 900)
                b["hormingStopRange"] = max(b.get("hormingStopRange", 0), 0.3 if fast else 3.0)
        if b != before:
            changed.append(r["id"])
    return changed


def main(argv):
    dry = "--dry" in argv
    want = {a for a in argv if not a.startswith("--")}
    for p in sorted(SPECS.glob("c95[2-4][0-9].json")):
        if (want and p.stem not in want) or (not want and p.stem in SKIP):
            continue
        data = load(p)
        changed = aim(data["rows"])
        if changed:
            print(f"{p.stem}: {len(changed)} bullet(s) {changed}")
            if not dry:
                p.write_text(json.dumps(data, indent=1) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main(sys.argv[1:])
