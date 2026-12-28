"""Static audit of every DS3 import's ranged / magic attacks: does each shot the AI can choose reach a damaging bullet?

    tools/.venv/Scripts/python.exe tools/ds3/bullet_chain_audit.py [ds3.id ...]

For every bosses/DarkSouls3/*/ai.json attack clip, the source TAE (extracted/ds3/src/<chr>/tae.json) events
type 1 (Attack Behavior) / 2 (Bullet Behavior) give behaviour judges; the installed roster spec
(extracted/sekiro/roster_specs/<model>.json) gives BehaviorParam (variation x judge) -> refType 1 -> Bullet ->
atkId_Bullet -> AtkParam_Npc, plus HitBulletID / intervalCreateBulletId children. Reported per clip:
  missing  a judge with no BehaviorParam row, a bullet / attack id with no row (the shot silently does nothing)
  nodmg    a bullet chain where no bullet carries an attack with damage
  short    the AI uses the clip beyond the bullet's reach (life x speed, + children), so it lands short
  nofx     a bullet chain without any sfxId_Bullet (invisible)
Output: logs/ds3_bullet_chain_audit.json and a table on stdout.

    tools/.venv/Scripts/python.exe tools/ds3/bullet_chain_audit.py --launch-aim

reports imported rows whose DS3 source had lockShootLimitAng > 0 but no homing.
These relied on source launch aim, which DLL actors do not supply. This is an
inventory of dependencies, not proof that every adapted row misses in game.
Output: logs/ds3_launch_aim_audit.json. Does not change specs or AI.

    tools/.venv/Scripts/python.exe tools/ds3/bullet_chain_audit.py --fit [ds3.id ...]

also starts every bullet attack no farther out than its shot reaches (fit(): owner 2026-12-08 "short fire" / "breath
does nothing": Fire Witch fireballs (13.5 m) and Deep Accursed's 4 m curse cloud were started from 30 m because a
bullet clip keeps the DS3 goal's band). build_ds3_enemy.install_package runs it for every installed definition.
"""
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SPECS = ROOT / "extracted/sekiro/roster_specs"
DAMAGE = ("atkPhys", "atkMag", "atkFire", "atkThun", "atkDark")


def read(p):
    return json.loads(re.sub(r"^\s*//.*$", "", Path(p).read_text(encoding="utf-8"), flags=re.M))


def launch_aim_rows(spec_paths=None, source_bullets=None):
    if source_bullets is None:
        source_bullets = {r["id"]: r["fields"] for r in
                          read(ROOT / "extracted/ds3/params/sekiro_names/Bullet.json")["rows"]}
    out = []
    for path in sorted(spec_paths if spec_paths is not None else SPECS.glob("c63*.json")):
        rows = read(path)["rows"]
        children = {r["set"][k] for r in rows if r["param"] == "Bullet"
                    for k in ("HitBulletID", "intervalCreateBulletId") if r["set"].get(k, -1) > 0}
        for row in rows:
            if row["param"] != "Bullet":
                continue
            # Older reviewed specs predate source_bullet metadata. Variant
            # namespaces differ by 100M; the source id stays in the low block.
            sid = row.get("source_bullet", (row["id"] - 1100000000) % 100000000)
            source = source_bullets.get(sid)
            if not source or source.get("lockShootLimitAng", 0) <= 0 or source.get("homingAngle", 0) != 0:
                continue
            b = row["set"]
            speed = max(b.get("initVellocity", 0), b.get("maxVellocity", 0))
            can_home = (b.get("homingAngle", 0) > 0 or b.get("homingAngleX", -1) > 0)
            search_dist = b.get("nolockTargetDist", -1)
            if search_dist == -1:
                search_dist = b.get("dist", 0)
            search = (b.get("autoSearchNPCThinkID", 0) > 0 and b.get("isEnableAutoHoming", 0)
                      and search_dist > 0)
            kind = ("stationary" if speed <= 0.5 else "child" if row["id"] in children else
                    "follow/placed" if b.get("FollowType", 0) or b.get("EmittePosType", 0) else "free release")
            out.append({"model": path.stem, "bullet": row["id"], "source_bullet": sid, "kind": kind,
                        "source_lock_angle": source["lockShootLimitAng"], "speed": speed,
                        "homing": b.get("homingAngle", 0), "pitch_homing": b.get("homingAngleX", -1),
                        "homing_begin": b.get("homingBeginDist", 0), "homing_stop": b.get("hormingStopRange", 0),
                        "shoot_yaw": b.get("shootAngle", 0), "shoot_pitch": b.get("shootAngleXZ", 0),
                        "num_shoot": b.get("numShoot", 1), "auto_search": bool(search),
                        "aim_missing": kind == "free release" and not (can_home and search)})
    return out


def launch_aim_main():
    rows = launch_aim_rows()
    for row in rows:
        print(f"{row['model']} {row['bullet']} <- {row['source_bullet']}  {row['kind']}; "
              f"lock {row['source_lock_angle']}; homing {row['homing']}/{row['pitch_homing']}; "
              f"search {row['auto_search']}; missing {row['aim_missing']}")
    print(f"{len(rows)} imported rows; {sum(r['aim_missing'] for r in rows)} free releases lack aim fields. "
          "Configured homing is not runtime target-acquisition proof.")
    target = ROOT / "logs/ds3_launch_aim_audit.json"
    target.parent.mkdir(exist_ok=True)
    target.write_text(json.dumps(rows, indent=1) + "\n", encoding="utf-8")


def judges(tae, clip):
    # Prefer the actual variant: an earlier a000_003000 must not hide
    # a002_003000 (Man-Grub: melee judge 10 vs spell judge 110).
    animation = next((a for a in tae if a["id"] == clip), None)
    if animation is None:
        animation = next((a for a in tae if a["id"] == clip % 1000000), None)
    if animation is None:
        return None
    out = []
    for e in animation["events"]:
        if e["type"] in (1, 2):
            j = e["params"].get("Behavior Judge ID")
            if j is not None and str(j).lstrip("-").isdigit():
                out.append((e["type"], int(j), round(float(e["start"]), 2)))
    return out


def audit_boss(folder):
    boss, ai = read(folder / "boss.json"), read(folder / "ai.json")
    model, chr_ = boss["spawn"]["model"], (boss.get("source") or {}).get("chr")
    spec_path, tae_path = SPECS / f"{model}.json", ROOT / f"extracted/ds3/src/{chr_}/tae.json"
    if not spec_path.exists() or not tae_path.exists():
        return None
    rows = read(spec_path)["rows"]
    by = {(r["param"], r["id"]): r for r in rows}
    npc = by.get(("NpcParam", boss["spawn"]["npc_param"]))
    if npc is None:
        return None
    var = npc["set"].get("behaviorVariationId")
    tae = read(tae_path)
    clips = {}
    for key, a in ai.get("attacks", {}).items():
        if isinstance(a, dict) and "animation" in a:
            c = clips.setdefault(a["animation"], {"max": 0.0, "min": 99.0})
            c["max"] = max(c["max"], float(a.get("max", 0)))
            c["min"] = min(c["min"], float(a.get("min", 0)))
    result = []
    for clip, rng in sorted(clips.items()):
        js = judges(tae, clip)
        if not js:
            continue
        issues, bullets, reach, dmg, fx, targeted, moving = [], [], 0.0, 0, False, False, False
        for kind, judge, t in js:
            beh = by.get(("BehaviorParam", 200000000 + var * 1000 + judge))
            if beh is None:
                issues.append(f"missing BehaviorParam judge {judge}")
                continue
            ref_type, ref = beh["set"].get("refType"), beh["set"].get("refId")
            if ref_type == 0:
                atk = by.get(("AtkParam_Npc", ref))
                if atk is None:
                    issues.append(f"missing AtkParam {ref}")
                elif sum(atk["set"].get(k, 0) for k in DAMAGE) > 0:
                    dmg += 1
                continue
            if ref_type != 1:
                continue
            seen, stack = set(), [ref]
            while stack:
                bid = stack.pop()
                if bid in seen or bid <= 0:
                    continue
                seen.add(bid)
                b = by.get(("Bullet", bid))
                if b is None:
                    issues.append(f"missing Bullet {bid}")
                    continue
                s = b["set"]
                bullets.append(bid)
                speed = max(s.get("initVellocity", 0), s.get("maxVellocity", 0))
                life = s.get("life", 0)
                # travel + the bullet's own sphere (hitRadiusMax is 0 on fixed-size bullets: Friede's 70 m blast)
                radius = max(s.get("hitRadius", 0), s.get("hitRadiusMax", 0))
                # EmittePosType != 0: placed at / around the target (Fire Witch's Profaned Flame = 3, up to 'dist')
                targeted |= bool(s.get("EmittePosType", 0))
                moving |= speed > 0
                reach = max(reach, ((life if life > 0 else 10) * speed if speed > 0 else 0) + radius)
                if s.get("sfxId_Bullet", -1) > 0 or s.get("sfxId_Hit", -1) > 0:
                    fx = True
                aid = s.get("atkId_Bullet", -1)
                if aid > 0:
                    atk = by.get(("AtkParam_Npc", aid))
                    if atk is None:
                        issues.append(f"bullet {bid}: missing AtkParam {aid}")
                    elif sum(atk["set"].get(k, 0) for k in DAMAGE) > 0:
                        dmg += 1
                for k in ("HitBulletID", "intervalCreateBulletId"):
                    if s.get(k, -1) > 0:
                        stack.append(s[k])
        if bullets:
            if not dmg:
                issues.append("nodmg: no bullet in the chain deals damage")
            if not fx:
                issues.append("nofx: no bullet effect")
            if reach + 1.0 < rng["max"]:
                issues.append(f"short: reach {reach:.1f} m < AI max {rng['max']:.1f} m")
        if targeted:
            issues = [i for i in issues if not i.startswith("short")]
        result.append({"clip": clip, "events": js, "bullets": bullets, "reach": round(reach, 1), "ai": rng, "issues": issues,
                       "targeted": targeted, "moving": moving})
    return {"id": boss["id"], "model": model, "clips": result}


DUMMY_REACH = 3.0
FIT_SHARE = 0.75  # start inside the shot's reach: a player who keeps moving walks out of an edge hit (as fit_reach)


def fit(folder):
    """Clamp each bullet attack's start distance (ai*.json attacks of this definition) to the body offset + 75 % of the
    chain's reach when the AI band starts it beyond offset + reach. Bullets with no measurable reach (< 1 m: hitbox
    helpers on melee swings, summon triggers) are left alone. Returns {attack key: [old max, new max]}."""
    r = audit_boss(folder)
    if r is None:
        return {}
    # a shot that never moves hits where its dummy poly is (weapon tip, mouth: up to a few metres out of the body)
    reach = {c["clip"]: c["reach"] + (0 if c["moving"] else DUMMY_REACH)
             for c in r["clips"] if c["bullets"] and c["reach"] >= 1.0 and not c["targeted"]}
    changed = {}
    for path in sorted(folder.glob("ai*.json")):
        ai = read(path)
        if not isinstance(ai.get("attacks"), dict):
            continue
        offset = float(ai.get("distance_offset_m", 0.0))
        dirty = False
        for key, a in ai["attacks"].items():
            if not isinstance(a, dict) or a.get("animation") not in reach:
                continue
            limit = offset + reach[a["animation"]]
            if a["max"] <= limit + 0.5:
                continue
            new_max = round(max(offset + FIT_SHARE * reach[a["animation"]], a.get("min", 0) + 0.5), 2)
            changed[f"{path.name}:{key}"] = [a["max"], new_max]
            ai.setdefault("bullet_reach_fitted", {})[key] = {"clip": a["animation"], "source_max": a["max"],
                                                            "reach": reach[a["animation"]]}
            a["max"] = new_max
            dirty = True
        if dirty:
            path.write_text(json.dumps(ai, indent=2) + "\n", encoding="utf-8")
    return changed


def main(only):
    out = []
    for f in sorted((ROOT / "bosses/DarkSouls3").glob("*/ai.json")):
        try:
            r = audit_boss(f.parent)
        except Exception as e:  # noqa: BLE001
            print(f"{f.parent.name}: {e}")
            continue
        if r is None or (only and r["id"] not in only):
            continue
        out.append(r)
        bad = [c for c in r["clips"] if c["issues"]]
        if bad:
            print(f"{r['id']} ({r['model']})")
            for c in bad:
                print(f"   {c['clip']:>8}  ai {c['ai']['min']:.1f}-{c['ai']['max']:.1f} m  bullets {len(c['bullets'])}  "
                      f"reach {c['reach']} m :: {'; '.join(c['issues'])}")
    (ROOT / "logs").mkdir(exist_ok=True)
    (ROOT / "logs/ds3_bullet_chain_audit.json").write_text(json.dumps(out, indent=1), encoding="utf-8")


if __name__ == "__main__":
    args = sys.argv[1:]
    if "--launch-aim" in args:
        launch_aim_main()
        sys.exit(0)
    if "--fit" in args:
        only = set(args) - {"--fit"}
        for f in sorted((ROOT / "bosses/DarkSouls3").glob("*/boss.json")):
            if only and read(f)["id"] not in only:
                continue
            for k, (old, new) in fit(f.parent).items():
                print(f"{f.parent.name} {k}: max {old} -> {new} m")
    main(set(a for a in args if a != "--fit"))
