"""Guns and strikes of docs/GUNS_V2.md -> DATA/weapons/{nw,ar}_*.json and DATA/nightwatch_callins.json; prints the balance tables.

    tools/.venv/Scripts/python.exe tools/nightwatch/data/make_weapons.py [--data data]      # default folder: data/guns_v2 (place.py)

One number decides a gun's damage: `ratio` = its sustained damage per second (all pellets hit one body, reloads included) divided by what
Nightreign's own melee weapons of the same rarity do with their R1 chain (native_dps.py, run once before). Damage per pellet follows from it."""
import json, math, random, statistics, sys
import place
from place import ROOT

IDS = json.loads((place.DATA/"nightwatch_ids.json").read_text(encoding="utf-8"))
DAMAGE = ROOT/"extracted/streams/weapons/root/data/weapons/base_damage.json"
NATIVE = ROOT/"extracted/nightwatch/native/native_dps.json"
SHARE = json.loads((ROOT/"data/streams/native_share.json").read_text(encoding="utf-8"))["native_share"]   # guns skip the enemy's defence
MELEE = ("20", "23", "25", "26", "27", "28", "30", "31", "32", "36", "38")        # native classes compared with; no shields, staves, torches
LIMIT = {2: (1.0, 1.3), 3: (1.0, 1.5)}       # also the bands of tools/streams/weapon_balance.py

mag = lambda loaded, free, style="magazine": dict(style=style, loaded=loaded, free=free)
fall = lambda start, end, least: dict(start=start, end=end, min=least)
NONE = fall(200, 200, 1.0)
RISE = [[0, 1], [.2, 1], [-.3, 1], [.5, .9], [.7, .8], [.4, .8], [-.5, .8], [-.8, .7], [-.4, .8], [.3, .8]]      # [side, up] factors of an automatic burst
GUNS = {   # posture = percent of the weapon's own poise damage per native hit, hit_level = strength of the hit reaction
    "nw_gravebloom": dict(name="Marrowgate", role="pump shotgun", plain="pump shotgun, 6 shells", tier=2, ratio=1.25, action="pump", automatic=False, clip=6, rate=1.2, pellets=9, pierce=1,
        spread_hip=6.0, spread_aim=3.8, recoil=3.2, recoil_side=.5, recoil_max=9, recoil_return=11, speed=190, range=30, falloff=fall(9, 24, .25),
        reload=dict(style="shells", shell_in=.4, shell_one=.5, shell_out=.35), radius=.12, posture=22, hit_level=2),
    "ar_dustwarden": dict(name="Dustwarden", role="sawn double barrel", plain="sawn-off double barrel, 2 shells, huge up close", tier=2, ratio=1.28, action="break", automatic=False, clip=2, rate=5, pellets=12, pierce=1,
        spread_hip=8.0, spread_aim=6.0, recoil=4.5, recoil_side=.9, recoil_max=11, recoil_return=12, speed=180, range=20, falloff=fall(5, 15, .15),
        reload=mag(1.6, 2.2, "break"), aim_speed=.8, radius=.12, posture=22, hit_level=2),
    "ar_tollkeeper": dict(name="Tollkeeper", role="automatic shotgun", plain="automatic shotgun, 12 shells", tier=3, ratio=1.46, action="auto", automatic=True, clip=12, rate=3.5, pellets=8, pierce=1,
        spread_hip=6.5, spread_aim=4.6, recoil=1.9, recoil_side=.6, recoil_pattern=RISE, recoil_max=10, recoil_return=10, speed=190, range=28, falloff=fall(8, 22, .25),
        reload=mag(2.0, 2.8), radius=.12, posture=13, hit_level=2),
    "nw_cinderhail": dict(name="Harrow", role="assault rifle", plain="assault rifle, 30 rounds", tier=2, ratio=1.2, action="auto", automatic=True, clip=30, rate=10, pellets=1, pierce=1,
        spread_hip=3.2, spread_aim=.6, recoil=.32, recoil_side=.12, recoil_pattern=RISE, recoil_max=5, recoil_return=14, speed=260, range=90, falloff=fall(40, 80, .55),
        reload=mag(1.5, 2.1), radius=.12, posture=8, hit_level=1),
    "ar_palisade": dict(name="Palisade", role="battle rifle", plain="semi-automatic battle rifle, 20 rounds", tier=2, ratio=1.25, action="semi", automatic=False, clip=20, rate=4.5, pellets=1, pierce=1,
        spread_hip=2.8, spread_aim=.25, recoil=1.1, recoil_side=.2, recoil_max=6, recoil_return=12, speed=300, range=120, falloff=fall(70, 120, .75), zoom=1.5,
        reload=mag(1.7, 2.4), radius=.11, posture=30, hit_level=1),
    "ar_threshold": dict(name="Threshold", role="machine gun", plain="belt-fed machine gun, 100 rounds, lie down with it", tier=3, ratio=1.45, action="belt", automatic=True, clip=100, rate=12, pellets=1, pierce=1,
        spread_hip=4.5, spread_aim=1.4, spread_prone=.25, recoil=.5, recoil_side=.28, recoil_pattern=RISE, recoil_max=7, recoil_return=9, speed=260, range=100, falloff=fall(45, 90, .55),
        reload=mag(4.0, 5.2, "belt"), aim_speed=.45, radius=.12, posture=9, hit_level=1),
    "nw_longvigil": dict(name="Farwarden", role="bolt-action sniper rifle", plain="bolt-action sniper rifle with a scope, 5 rounds", tier=2, ratio=1.15, action="bolt", automatic=False, clip=5, rate=.8, pellets=1, pierce=2,
        spread_hip=3.0, spread_aim=.04, recoil=4.0, recoil_side=.3, recoil_max=8, recoil_return=9, speed=420, range=180, falloff=NONE, zoom=4,
        reload=mag(2.0, 2.7), aim_speed=.5, radius=.1, posture=130, hit_level=2),
    "ar_stillwater": dict(name="Stillwater", role="marksman rifle", plain="semi-automatic marksman rifle with a scope, 10 rounds", tier=2, ratio=1.15, action="semi", automatic=False, clip=10, rate=3, pellets=1, pierce=1,
        spread_hip=2.8, spread_aim=.08, recoil=1.8, recoil_side=.25, recoil_max=7, recoil_return=10, speed=360, range=150, falloff=NONE, zoom=3,
        reload=mag(1.7, 2.4), aim_speed=.55, radius=.1, posture=45, hit_level=1),
    "ar_lastword": dict(name="Closing Argument", role="anti-armour rifle", plain="heavy anti-armour rifle, 5 rounds, shoots through everything", tier=3, ratio=1.4, action="bolt", automatic=False, clip=5, rate=.6, pellets=1, pierce=20,
        spread_hip=4.0, spread_aim=.04, recoil=7.0, recoil_side=.6, recoil_max=12, recoil_return=8, speed=500, range=200, falloff=NONE, zoom=5, push_back=1.0,
        reload=mag(2.7, 3.6), aim_speed=.35, radius=.14, posture=380, hit_level=3),
    "nw_kilnmouth": dict(name="Doorbreaker", role="rocket launcher", plain="rocket launcher, 1 rocket", tier=2, ratio=1.15, action="rocket", automatic=False, clip=1, rate=1, pellets=1, pierce=1,
        spread_hip=2.5, spread_aim=.3, recoil=4.0, recoil_side=.4, recoil_max=8, recoil_return=9, speed=50, range=120, falloff=NONE, blast=4.0, push_back=.6,
        reload=mag(2.7, 3.6, "rocket"), aim_speed=.45, radius=.25, posture=320, hit_level=3),
    "ar_kingsfall": dict(name="Crownbreaker", role="four-tube rocket launcher", plain="four-tube rocket launcher, its rockets steer to the locked-on enemy", tier=3, ratio=1.35, action="rocket", automatic=False, clip=4, rate=1.2, pellets=1, pierce=1,
        spread_hip=3.0, spread_aim=.5, recoil=3.0, recoil_side=.5, recoil_max=9, recoil_return=9, speed=45, range=120, falloff=NONE, blast=3.5, homing=35, push_back=.4,
        reload=mag(4.2, 5.4, "rocket"), aim_speed=.4, radius=.25, posture=220, hit_level=3),
    "ar_wasp": dict(name="Wasp", role="submachine gun", plain="submachine gun, 32 rounds, full speed while aiming", tier=2, ratio=1.25, action="auto", automatic=True, clip=32, rate=14, pellets=1, pierce=1,
        spread_hip=3.4, spread_aim=1.3, recoil=.26, recoil_side=.14, recoil_pattern=RISE, recoil_max=5, recoil_return=15, speed=200, range=50, falloff=fall(16, 40, .4),
        reload=mag(1.2, 1.7), aim_speed=1.0, radius=.12, posture=6, hit_level=1),
    "ar_curfew": dict(name="Curfew", role="pistol", plain="pistol, 15 rounds, as fast as you click", tier=2, ratio=1.15, action="semi", one_handed=True, automatic=False, clip=15, rate=9, pellets=1, pierce=1,
        spread_hip=2.4, spread_aim=.7, recoil=.9, recoil_side=.2, recoil_max=6, recoil_return=16, speed=180, range=50, falloff=fall(20, 45, .5),
        reload=mag(.9, 1.25), aim_speed=1.0, radius=.12, posture=10, hit_level=1),
    "ar_ironvow": dict(name="Iron Vow", role="heavy revolver", plain="heavy revolver, 6 rounds, very hard hits", tier=3, ratio=1.45, action="revolver", one_handed=True, automatic=False, clip=6, rate=2.2, pellets=1, pierce=1,
        spread_hip=2.6, spread_aim=.35, recoil=3.6, recoil_side=.4, recoil_max=9, recoil_return=11, speed=240, range=70, falloff=fall(30, 60, .6),
        reload=mag(2.1, 2.7, "revolver"), aim_speed=.85, radius=.13, posture=170, hit_level=2)}
CLICKS = {"ar_curfew": 6.5}                             # shots per second a hand really manages, for the balance only

CAPTIONS = {
    "nw_gravebloom": "A pump-action shotgun, its walnut worn pale by one pair of hands.\nEvery shell is seated by thumb.\n\nThe gate it once guarded is gone. The gun was never told.",
    "ar_dustwarden": "A double-barrelled shotgun, cut down to the length of a forearm.\nBoth barrels answer almost as one, and only up close.\n\nSawn short by a farmer who had stopped expecting rabbits.",
    "ar_tollkeeper": "An automatic shotgun fed from a deep magazine.\nHolds its roar for as long as the trigger is held.\n\nEverything that crosses the bridge pays. Most of it pays at once.",
    "nw_cinderhail": "A plain steel assault rifle with a thirty-round magazine.\nNeither the strongest nor the finest, but it is never the wrong one.\n\nDrag it across a field, and nothing is left standing in the furrow.",
    "ar_palisade": "A battle rifle of wood and heavy steel, one hard shot to each pull.\nStrikes true at long range.\n\nTwenty rounds make a fence. Stay on this side of it.",
    "ar_threshold": "A belt-fed machine gun, too heavy to be polite with.\nKicks wildly when standing, lies still as stone when its bearer does.\n\nOne man in a doorway, and the night had to go around.",
    "nw_longvigil": "A bolt-action rifle with a long scope.\nThe bullet passes through the first body and into the next.\n\nWhoever carried it was seldom thanked, being too far away to be seen.",
    "ar_stillwater": "A marksman's rifle that loads itself between shots.\nHolds its aim well enough to shoot again before the echo.\n\nBreathe out. Wait for the surface to settle.",
    "ar_lastword": "A rifle as long as its bearer, made to stop armour.\nThe bullet goes through whatever it meets, and the shooter is shoved back for it.\n\nThere is seldom a reply.",
    "nw_kilnmouth": "A shoulder tube that holds a single rocket.\nBursts wide enough to clear a room, and takes its time to load again.\n\nKnocking was considered.",
    "ar_kingsfall": "Four launch tubes in one iron frame.\nIts rockets lean toward the foe held in lock-on.\n\nA crown is only a taller thing to aim at.",
    "ar_wasp": "A small submachine gun with a furious rate of fire.\nLight enough to run with while aiming.\n\nOne sting is nothing. It does not deal in ones.",
    "ar_curfew": "A service pistol with fifteen rounds.\nShoots as fast as the finger can, and reloads in a moment.\n\nWhen the bell rings, be indoors or be holding this.",
    "ar_ironvow": "A heavy revolver that takes six thick cartridges.\nEach one lands like a hammer and staggers what it hits.\n\nSix promises, all of them kept."}

# the owner, 2026-12-26: strikes are used once, so they do a very large amount of damage.
# damage = HP at level 15 of one shell / rocket / bomb / shot, for the beam and the rapid fire of one tick / one burst
STRIKES = {
    "st_skylance": dict(name="Skyfire Lance", plain="a beam from the sky that hunts enemies for 12 s", rarity=3, delay=2.0, duration=12, radius=3.0, rate=4, speed=4.0, range=30, damage=280, share=0.55, edge=.6, posture=20),
    "st_titan": dict(name="Titan Barrage", plain="15 huge shells over 12 s, all around the beacon", rarity=2, delay=2.5, duration=12, shells=15, area=20, radius=6, damage=4500, share=0.4, edge=.4, posture=250),
    "st_marching": dict(name="Marching Thunder", plain="5 rows of shells that walk away from you, 40 m", rarity=2, delay=2.0, duration=8, rows=5, shells=4, length=40, width=18, interval=.15, radius=5, damage=4200, share=0.4, edge=.5, posture=220),
    "st_judgement": dict(name="Judgement Spike", plain="one shot from the sky at the strongest enemy within 40 m", rarity=3, delay=1.5, shells=1, range=40, radius=1.5, damage=16000, share=0.5, edge=1.0, posture=1000),
    "st_ironrain": dict(name="Iron Rain", plain="rapid fire from the sky for 5 s", rarity=2, delay=1.5, duration=5, shells=60, rate=12, area=10, radius=2.5, damage=1300, share=0.4, edge=.6, posture=60),
    "st_widowbell": dict(name="Widowbell", plain="one very heavy bomb, 14 m blast", rarity=3, delay=2.0, fuse=1.0, shells=1, radius=14, damage=15000, share=0.55, edge=.35, posture=800),
    "st_scatter": dict(name="Scatterwing", plain="20 small bombs across a wide strip", rarity=2, delay=1.5, duration=1.2, shells=20, length=16, width=20, radius=3.5, damage=3800, share=0.4, edge=.5, posture=120),
    "st_talon": dict(name="Talon Volley", plain="three rockets that steer to the largest enemy", rarity=2, delay=1.5, shells=3, interval=.35, range=25, homing=180, speed=70, radius=3, damage=3800, share=0.4, edge=.5, posture=350)}
RETIRED = {   # not in drops, shops or the Give list ("award" missing); an old save may still hold one
    "ci_fallingstar": dict(name="Falling Star", delay=2.5, radius=6, blasts=1, damage=2500, edge=0.5, throw_range=30, throw_ahead=12, hit_effect=0),
    "ci_ploughline": dict(name="Ploughline", delay=2.0, radius=3, blasts=7, length=24, interval=0.12, damage=900, edge=0.6, throw_range=30, throw_ahead=12, hit_effect=0),
    "ci_lantern": dict(name="Watchful Lantern", delay=0.6, duration=25, range=25, rate=3, damage=25, throw_range=30, throw_ahead=12, hit_effect=0),
    "ci_hearth": dict(name="Hearth Cache", delay=0.6, radius=5, duration=12, heal=0.02, refill=True, throw_range=30, throw_ahead=6)}


def native(tier):
    """HP/s of the native melee weapons of this rarity at level 1..15, mean of the class medians"""
    d = json.loads(NATIVE.read_text(encoding="utf-8"))[str(tier)]; use = [d[c][1] for c in MELEE if c in d]
    return [statistics.mean(x[k] for x in use) for k in range(15)], min(x[14] for x in use), max(x[14] for x in use)


def upgrades(tier):
    """growth by smithing stones: the staged melee weapons of the same rarity (as bowgun_stage.py)"""
    guns = {str(x["id"]) for k in ("lbg", "hbg") for d in [json.loads((ROOT/f"data/weapons/mhw_{k}.json").read_text(encoding="utf-8"))] for x in (d["weapon"], *d["variants"])}
    same = [v for k, v in json.loads(DAMAGE.read_text(encoding="utf-8")).items() if k not in guns and len(v) == 4-tier]
    return [round(sum(d[u][14] for d in same)/sum(d[0][14] for d in same), 4) for u in range(4-tier)]


def cycle(key, g):
    """seconds of one emptied clip with its reload (the reload may start right after the last shot)"""
    r = g["reload"]
    return (g["clip"]-1)/min(g["rate"], CLICKS.get(key, 99)) + (r["free"] if r["style"] != "shells" else r["shell_in"]+g["clip"]*r["shell_one"]+r["shell_out"])


def write(path, doc): path.write_text(json.dumps(doc, indent=1, ensure_ascii=False)+"\n", encoding="utf-8")


def expected(s, body=.8, runs=4000):
    """HP a resting single enemy takes on average, beacon within 2 m of it: a plain model of the patterns, not the DLL's code"""
    rng = random.Random(1); total = 0
    def part(d, r): k = min(1, max(0, (max(0, d-body)/r-.5)*2)); return (1-k*(1-s["edge"]))*s["damage"] if d-body <= r else 0
    for _ in range(runs):
        a, off = rng.random()*math.tau, 2*math.sqrt(rng.random()); x, y = off*math.cos(a), off*math.sin(a)
        if "area" in s:
            for _ in range(s["shells"]): b, r = rng.random()*math.tau, s["area"]*math.sqrt(rng.random()); total += part(math.hypot(r*math.cos(b)-x, r*math.sin(b)-y), s["radius"])
        elif "rows" in s: total += sum(part(math.hypot((n/(s["shells"]-1)-.5)*s["width"]-x, k*s["length"]/(s["rows"]-1)-y), s["radius"]) for k in range(s["rows"]) for n in range(s["shells"]))
        elif "width" in s: total += sum(part(math.hypot((rng.random()-.5)*s["width"]-x, (rng.random()-.5)*s["length"]-y), s["radius"]) for _ in range(s["shells"]))
        elif "rate" in s: total += s["damage"]*s["rate"]*s["duration"]
        else: total += s["damage"]*s["shells"] if "range" in s else part(off, s["radius"])
    return total/runs


def main():
    assert set(GUNS) == set(IDS["weapons"]) == set(CAPTIONS) and set(STRIKES) | set(RETIRED) == set(IDS["goods"])
    (place.DATA/"weapons").mkdir(parents=True, exist_ok=True); base = {t: native(t) for t in (2, 3)}
    for t, (c, lo, hi) in base.items(): print(f"native {('', '', 'epic', 'legendary')[t]} melee, R1 chain: {c[0]:.0f} HP/s at level 1, {c[14]:.0f} at level 15 (classes {lo:.0f}-{hi:.0f})")
    print("\n| gun | type | tier | clip x pellets | cycle s | HP per pellet lv1 / lv15 | HP per shot lv15 | HP/s lv15 | x native |\n|---|---|---|---|---|---|---|---|---|")
    for key, g in GUNS.items():
        ids, full = IDS["weapons"][key], dict(g); tier, ratio, posture, level = (g[k] for k in ("tier", "ratio", "posture", "hit_level")); ref = base[tier][0]
        if not LIMIT[tier][0] <= ratio <= LIMIT[tier][1] or tier < 2: raise SystemExit(f"{key}: ratio or tier outside the owner's limits")
        damage = round(SHARE*ratio*ref[14]*cycle(key, g)/(g["clip"]*g["pellets"]), 2); rate = damage*g["clip"]*g["pellets"]/cycle(key, g); first = ref[0]/ref[14]
        for k in ("ratio", "posture", "hit_level"): full.pop(k)
        full = {**dict(zoom=1, homing=0, one_handed=False, aim_speed=.6, spread_prone=round(.4*g["spread_aim"], 3), gravity=0, charge=None, blast=0, push_back=0), **full}
        print(f"| {g['name']} ({key}) | {g['role']} | {tier} | {g['clip']} x {g['pellets']} | {cycle(key, g):.2f} | {damage*first:.0f} / {damage:.0f} | {damage*g['pellets']:.0f} | {rate:.0f} | {rate/ref[14]:.2f} |")
        doc = {"comment": "Written by tools/nightwatch/data/make_weapons.py; contract docs/GUNS_V2.md. damage = HP of one pellet (rockets: of the blast) at level 15 without upgrades; "
                          "multiply by level_curve[level-1] and upgrade_factor[upgrade] (upgrade = item id - weapon.id). Angles in degrees, half cone; metres; seconds; homing degrees per second.",
               "runner": "nightwatch", "key": key, **full, "damage": damage, "level_curve": [round(x/ref[14], 4) for x in ref], "upgrade_factor": upgrades(tier),
               "native": {"comment": "values of the native bullet (stage_rows.py): posture = percent of the weapon's own poise damage, hit_level = strength of the hit reaction, "
                          "damage = its token attack in percent; dll_share = part of `damage` the DLL writes, so that both together give the full number",
                          "damage": 2, "dll_share": 1.0 if damage > 120 else .95, "posture": posture, "hit_level": level},
               "clips": {**IDS["clips"], **IDS["gun_clips"].get(key, {})}, "sounds": {s: f"{key}_{s}" for s in ("shot", "hit", "reload", "empty")}, "fx": {s: f"{key}_{s}" for s in ("tracer", "hit")},
               "bullet": IDS["bullets"][key], "weapon": {**ids, "id": ids["weapon"], "name": g["name"], "caption": CAPTIONS[key], "tier": tier}}
        write(place.DATA/f"weapons/{key}.json", doc)
    if "--guns" in sys.argv: print("\nguns only: nightwatch_callins.json left as it is"); return
    print("\n| strike | rarity | damage each | one resting enemy, average (model) | = seconds of a native epic weapon |\n|---|---|---|---|---|"); ref = base[2][0]; table = {}
    for key, s in STRIKES.items():
        e = expected(s); s = {**s, "share_hit": round(min(s["share"]*s["damage"]/e, .2 if s["shells"] > 1 else 1) if "shells" in s else s["share"]*s["damage"]/e, 4)}; print(f"| {s['name']} ({key}) | {s['rarity']} | {s['damage']} | {e:.0f} | {e/ref[14]:.0f} |")
        table[key] = {"kind": key[3:], **s, "hit_effect": 0, "throw_range": 30, "throw_ahead": 12, "carried": 1, "max_carried": 1,
                      "goods": IDS["goods"][key], "marker": IDS["effects"][key]["use"], "award": IDS["goods_awards"][key]["trigger"]}
    for key, s in RETIRED.items(): table[key] = {"kind": key[3:], "retired": True, **s, "goods": IDS["goods"][key], "marker": IDS["effects"][key]["use"], "max_carried": 2}
    write(place.DATA/"nightwatch_callins.json", {**({"native_rows": True} if place.LIVE or (place.DATA/"nightwatch_strike_rows.json").exists() else {}), "comment": "Written by tools/nightwatch/data/make_weapons.py; docs/GUNS_V2.md. HP at level 15 (level_curve). damage = one shell / bomb / rocket / shot, for skylance one tick "
          "(rate = ticks per second), for ironrain one burst. radius = reach of one blast (skylance: of the beam); area = radius of the circle the shells fall in; delay = landing to first effect; duration = first to last effect; "
          "fuse = seconds a fallen bomb lies there; rows x shells, length = first to last row (scatter: depth of the strip), width = across the throw; interval = seconds between neighbours; range = metres in which targets are looked for; "
          "speed = m/s of beam or rocket; homing = degrees per second; posture = percent of a weapon's poise damage (6.5), a wish: HP writes cannot do it; edge = part of the damage left at the rim (full in the inner half); "
          "share = part of an enemy's full HP the whole strike takes from it on average, bosses too, when that is more than the plain damage (so strikes stay strong in later loops); share_hit = the same for one hit; carried = most of a kind in the bag. retired = rows stay for old saves, no award.", "level_curve": [round(x/ref[14], 4) for x in ref], "callins": table})
    print("\nwrote", place.DATA)


if __name__ == "__main__": main()
