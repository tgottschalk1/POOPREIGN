"""Driver rules shared by the builder (ror2_controller.py) and by this patcher, which brings the shipped ror2.json files to
the same rules without a rebuild of the models.
    tools/.venv/Scripts/python.exe tools/ror2/source_rules.py [--check] [key...]
 - los / fire_los: the drivers' line of sight requirements (selection / activation).
 - ranged bands: an attack that launches something at 50 m or more keeps its player-relative distance. Its band was scaled
   with the body whenever the same skill also swings (Imp Overlord spikes) or another band was close to it (Dunestrider pots).
 - reviewed hit numbers from the roster (source_hits).
 - signatures: the moves that belong to one boss only (volleys, tar tether, acid pools, cover)."""
import argparse
import json
import math
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SLOTS = {0: "primary", 1: "secondary", 2: "utility", 3: "special"}
PLAYER_RADIUS = 0.5
RANGED_FROM = 50.0


def sight(d):
    return {"los": bool(d.get("selectionRequiresTargetLoS")), "fire_los": bool(d.get("activationRequiresTargetLoS"))}


def ranged(d, slot, skills, worm=False):
    """True when this driver's outer band belongs to a launched attack."""
    top = d.get("maxDistance")
    if worm or slot not in skills or not isinstance(top, (int, float)) or not math.isfinite(top) or top < RANGED_FROM:
        return False
    return any(h["kind"] in ("projectile", "hitscan") for st in skills[slot]["steps"] for h in st.get("hits") or [])


def source_hits(cfg, skills):
    """Roster "source_hits": {state: {kind: {field: value}}} on the finished hits. Returns the changes made."""
    changed = []
    for skill in skills.values():
        for st in skill["steps"]:
            for h in st.get("hits") or []:
                for k, v in ((cfg.get("source_hits") or {}).get(st["state"], {}).get(h["kind"]) or {}).items():
                    if h.get(k) != v:
                        changed.append(f"{st['state']}.{k} {h.get(k)} -> {v}")
                        h[k] = v
    return changed


def volley(steps, state, starts):
    """Spread the shots of `state` over its consecutive steps: starts are seconds from the first of them. The first hit
    is the template, and its muzzle flash repeats with every shot."""
    run = [s for s in steps if s["state"] == state]
    hit = next(h for s in run for h in s.get("hits") or [])
    flash = next((v for s in run for v in s.get("vfx") or [] if v["type"] == "flash"), None)
    before, begin = json.dumps(run), 0.0
    for i, s in enumerate(run):
        end = begin + s["duration"]
        mine = [round(t - begin, 4) for t in starts if begin <= t < end or (i == len(run) - 1 and t >= end)]
        s["hits"] = [{**hit, "t": t, "end": round(t + .1, 4)} for t in mine]
        s["vfx"] = [v for v in s.get("vfx") or [] if v["type"] != "flash"] + ([{**flash, "t": t} for t in mine] if flash else [])
        begin = end
    return json.dumps(run) != before


def signatures(cfg, skills):
    """One boss's own moves. Numbers are the state configurations in gameplay.json unless marked as an estimate."""
    before = json.dumps(skills)
    done = []

    def steps(slot):
        return (skills.get(slot) or {}).get("steps") or []

    def hits(slot, state):
        return [h for s in steps(slot) if s["state"] == state for h in s.get("hits") or []]
    body = cfg.get("body")
    if body == "ClayBossBody":
        # minGrenadeCount 5 at baseTimeBetweenShots 0.2; tarballCountMax 3 at 1 s (squeezed to the clips' 1.87 s)
        volley(steps("primary"), "FireBombardment", [.12, .32, .52, .72, .92])
        volley(steps("secondary"), "FireTarball", [.21, .95, 1.69])
        # Full strikes on every shot made 3.5 times the damage. These keep the source's 1 : 2 between pot and tarball.
        for h in hits("primary", "FireBombardment"):
            h["strike"] = "StrikeRor2D25P2K10"
        for h in hits("secondary", "FireTarball"):
            h["strike"] = "StrikeRor2D47P2K10"
        channel = next((s for s in steps("special") if s["state"] == "Recover" and s.get("hits")), None)
        if channel:
            # maxTetherDistance 50, tetherMulchDistance 10. The reel speed (4 m/s) and the heal rate are estimates: a
            # running player gets away, and a whole channel in the pot's reach heals the 20 % it always healed before.
            length = channel["duration"]
            channel["effects"] = [{"kind": "tether", "at": .05, "until": length, "range": 50.0, "radius": 10.0, "distance": 3.0,
                                   "strength": 4.0, "amount": round(.2 / length, 5)}]
            for h in channel["hits"]:
                h.update(radius=10.0, tethered=True)
    elif body == "VagrantBody":
        for h in hits("primary", "JellyBarrage"):
            h.update(count=6, interval=.3333)          # missileSpawnFrequency 3 over baseDuration 2
        for h in hits("special", "FireMegaNova"):
            h["terrain_cover"] = True                  # the nova needs a clear line to its victim
    elif body == "BeetleQueen2Body":
        for h in hits("primary", "FireSpit"):
            # BeetleQueenAcid lives 15 s. Its radius is an estimate. The strike carries the full spit damage, so it ticks
            # every 2.5 s, which gives the acid's own damage per second.
            h.update(pool_life=15.0, pool_radius=3.0, pool_interval=2.5, pool_ghost="BeetleQueenAcidGhost")
        for h in hits("secondary", "SpawnWards"):
            # One orb per player, orbTravelSpeed 30, that always arrives and leaves a ward there. The ward weakens the
            # player in the source; here it is a weak hazard. Its life (10 s) and radius (3 m) are estimates.
            h.update(count=1, spread=0.0, speed=19.2, homing=360.0, life=8.0, radius=.5, blast=0.0, strike="StrikeRor2D10M2K10",
                     pool_life=10.0, pool_radius=3.0, pool_interval=1.0, pool_ghost="BeetleQueenAcidGhost")
    elif body == "ImpBossBody":
        for s in steps("primary"):
            if s["state"] == "FireVoidspikes" and s.get("clip") == 3011:    # the left hand's clip (HandL.hitBoxActive)
                for h in s.get("hits") or []:
                    if h["kind"] == "melee":
                        h["boxes"] = [{**b, "a": 302, "b": 303} for b in h["boxes"]]
                    else:
                        h["dummy"] = 103                                     # FireVoidspikesL
        for h in hits("primary", "FireVoidspikes"):
            if h["kind"] == "projectile":
                h["speed_step"] = round(h["speed"] / 12.0, 3)   # projectileSpeed 120, -10 per spike
    elif body == "FalseSonBossBody":
        for h in hits("utility", "CorruptedPathsDash"):
            h["boxes"] = [{"a": 304, "b": 305, "r": 5.888}]     # its own StepBrothers group, not the club
    elif cfg.get("folder") == "Grandparent":
        for h in hits("special", "ChannelSun"):
            h["terrain_cover"] = True                  # the sun burns only what it can see
    if json.dumps(skills) != before:
        done.append(f"signature moves of {cfg.get('name')}")
    return done


def patch(key, cfg, r):
    g = json.loads((ROOT / "extracted/ror2" / key / "gameplay.json").read_text(encoding="utf-8"))
    changed, used = source_hits(cfg, r["skills"]) + signatures(cfg, r["skills"]), set()
    reach = float((g.get("capsule") or {}).get("radius", 0.5)) + PLAYER_RADIUS
    overrides = cfg.get("driver_overrides") or {}
    for d in g["ai"]:
        name, slot = d.get("customName") or "", SLOTS.get(d["skillSlot"], "")
        i = next((i for i, o in enumerate(r["drivers"]) if i not in used and o["name"] == name and o["skill"] == slot), None)
        if i is None:
            continue
        used.add(i)
        o, new = r["drivers"][i], sight(d)
        if ranged(d, slot, r["skills"], bool(cfg.get("worm"))) and "max_gap" not in overrides.get(name, {}):
            new["max_gap"] = round(max(0.0, float(d["maxDistance"]) - reach), 3)
        for k, v in new.items():
            if o.get(k, False) != v:
                changed.append(f"{name or slot or 'chase'}.{k} {o.get(k)} -> {v}")
                o[k] = v
    for k, extra in enumerate(cfg.get("extra_attacks", [])):
        for o in r["drivers"]:
            if o["skill"] == f"extra{k}" and "below_hp" in extra and o["max_hp"] != extra["below_hp"]:
                changed.append(f"{o['name']}.max_hp {o['max_hp']} -> {extra['below_hp']}")
                o["max_hp"] = extra["below_hp"]
    return changed


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("keys", nargs="*")
    ap.add_argument("--check", action="store_true", help="only list what would change; exit 1 when something would")
    a = ap.parse_args()
    roster = json.loads((ROOT / "data/ror2_roster.json").read_text(encoding="utf-8"))["models"]
    total = 0
    for key in a.keys or roster:
        path = ROOT / "bosses/RiskOfRain2" / roster[key]["folder"] / "ror2.json"
        r = json.loads(path.read_text(encoding="utf-8"))
        changed = patch(key, roster[key], r)
        total += len(changed)
        for c in changed:
            print(f"{key}: {c}")
        if changed and not a.check:
            path.write_text(json.dumps(r, indent=1), encoding="utf-8")
    print(f"{total} change(s)")
    return 1 if a.check and total else 0


if __name__ == "__main__":
    raise SystemExit(main())
