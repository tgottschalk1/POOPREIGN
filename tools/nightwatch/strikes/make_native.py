"""Nightreign's own explosions for strikes and rockets (docs/GUNS_V2.md):
  DATA/nightwatch_fx.json           section "native" (effects by name, bullets of every strike) and the st_* sounds; everything else in the file is kept
  DATA/nightwatch_strike_rows.json  Bullet + AtkParam_Pc rows for stage_rows.py ({"rows": [...]}, format of tools/streams/regulation.py)
  docs/GUNS_V2.md                   the table below the last heading
usage: tools/.venv/Scripts/python.exe tools/nightwatch/strikes/make_native.py [--data data]     (run again after make_fx_json.py: that one drops the section)
Reads the game's tables, checks every donor row, field and effect file; writes nothing if one is wrong."""
import json, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT/"tools/streams"))
import regulation as R  # noqa: E402
from param_codec import schema_for  # noqa: E402
DATA = ROOT/(sys.argv[sys.argv.index("--data")+1] if "--data" in sys.argv else "data/guns_v2")
BANK = ROOT/"extracted/critical_vfx_assets/sfxbnd_commoneffects.ffxbnd.dcx.unpacked"

# name: (effect, bullet row it was found on, whose attack that is, metres (radius of that attack), its own sound, what for)
E = dict(
    blast_small=(300125, 13030001, "Fire Pot, the thrown pot's blast", 4, 300122, "Iron Rain; a round that bursts"),
    blast_flame=(524008, 10601050, "burst of a charged Flame Sling", 2, 524008, "smaller than the pot, no smoke"),
    blast_medium=(524028, 10610051, "charged Giantsflame Take Thee (the Fire Giant's flame)", 3.5, 524028, "Scatterwing; a light rocket"),
    barrel=(800140, 87001000, "EXPLOSIVE BARREL: AssetEnvironmentGeometryParam 217060, 217062-217065, 568451, 4698 break into bullet 87001000", 5, 800140, "Marching Thunder, Talon Volley, ring of Widowbell; rockets"),
    enemy_fireblast=(800601, 100911, "enemy or trap blast without a name; leaves ground_fire behind", 4, 800601, "alternative to the barrel with burning ground"),
    blast_large=(460000, 30900001, "Wylder's charged Onslaught Stake: the largest amber explosion with smoke", 4.5, 460000, "Titan Barrage, Judgement Spike, Widowbell; heavy rockets"),
    blast_large_b=(460010, 30900006, "Wylder's uncharged Onslaught Stake", 3, 460010, "same look, two thirds of the size: rockets"),
    blast_huge=(450633, 2116, "Devourer of Worlds (Rykard's serpent weapon): burst 10 m wide with a very bright glow", 10, 0, "centre of Widowbell only: the glow fills the screen when close"),
    fire_column=(450342, 2031, "Taker's Flames (Rykard's Blasphemous Blade): pillar of fire about 12 m high, 1.2 s", 1.7, 450342, "foot of Skyfire Lance, Judgement Spike"),
    ground_fire=(800602, 100912, "burning ground left by enemy_fireblast", 5, 800602, "burns 3 s with its bullet; then ends by itself"),
    ground_magma=(450012, 2015, "Eruption, lava pool", 1.5, 524504, "burns as long as its bullet lives (4 s there)"),
    dust_small=(690003, 4770253, "golem stomp: dust ring (no bullet of the game carries it: the row of dust_medium is the pattern)", 3.5, 0, "under small blasts"),
    dust_medium=(690006, 4770253, "Valiant Gargoyle landing", 5, 0, "under large blasts"),
    dust_large=(690009, 4510921, "Ancient Dragon landing", 8, 0, "Judgement Spike"),
    dust_huge=(690011, 4450230, "Walking Mausoleum stomp", 11, 0, "Widowbell"),
    shell_big=(524027, 10610050, "charged Giantsflame Take Thee in flight: 1.2 m fireball with trail and light", 0.4, 524027, "falling shells; a burning rocket"),
    shell_small=(524002, 10601000, "Flame Sling in flight", 0.2, 524002, "small falling shells"),
    rocket_flame=(524007, 10601050, "charged Flame Sling in flight", 0.3, 524007, "engine flame of a rocket"),
    muzzle=(515000, None, "native muzzle flash, small (already used by the guns)", 0.5, 0, "guns"),
    muzzle_big=(515010, None, "native muzzle flash, large (already used by the guns)", 1, 0, "guns, launcher"),
)
PATTERN = {"dust_small"}      # bullet row is only the pattern, the effect number is set by us
# strike: hit (effect, dmgLevel, knockback) + what else is seen
P = dict(
    st_skylance=dict(blast=("fire_column", 2, .5), fire="ground_fire"),
    st_titan=dict(blast=("blast_large", 10, 2.75), with_=["dust_medium"], fire="ground_fire", shell="shell_big"),
    st_marching=dict(blast=("barrel", 7, 2), with_=["dust_small"], shell="shell_big"),
    st_judgement=dict(blast=("blast_large", 10, 1.5), with_=["fire_column", "dust_large"]),
    st_ironrain=dict(blast=("blast_small", 3, .5), shell="shell_small"),
    st_widowbell=dict(blast=("blast_large", 10, 4), with_=["blast_huge", "dust_huge"], ring=("barrel", 6), fire="ground_fire", land="dust_small"),
    st_scatter=dict(blast=("blast_medium", 4, 1), shell="shell_small"),
    st_talon=dict(blast=("barrel", 7, 1.5), with_=["dust_small"]),
)
NOTHING = 9281180            # attack row without damage, posture or reaction, for bullets that are only looked at
SPEED = 90.                  # shells; in flight 0.5 s = kFall in callins_rules.hpp
SLOT = dict(with_=1, ring=3, fire=4, shell=5, land=6)       # +0 is the blast; ten ids are reserved for every strike
STILL = dict(HitBulletID=-1, isHitBothTeam=0, spEffectIDForShooter=-1, **{f"spEffectId{i}": -1 for i in range(5)}, intervalCreateBulletId=-1, createLimitGroupId=0, EmittePosType=0, FollowType=0,
             launchConditionType=0, isPenetrateMap=1, isPenetrateChr=1, isPenetrateObj=1, gravityInRange=0., gravityOutRange=0., homingAngle=0, numShoot=1, sfxId_Hit=-1)

def build(ids, strikes):
    rows, plan = [], {}
    def add(param, i, src, **v): rows.append(dict(param=param, id=i, copy_from=src, **{"from": "streams"}, set=v))
    def look(i, name, **v):
        add("Bullet", i, E[name][1], **STILL | dict(sfxId_Bullet=E[name][0], atkId_Bullet=NOTHING, hitRadius=.01, hitRadiusMax=.01, initVellocity=0., maxVellocity=0., minVellocity=0., dist=0.) | v); return i
    add("AtkParam_Pc", NOTHING, 10030001, atkFire=0, atkPhys=0, atkStam=0, atkSuperArmor=0., dmgLevel=0, knockbackDist=0., friendlyTarget=0, selfTarget=0)
    for key, p in P.items():
        base, c = ids["bullets"][key]["blast"], strikes[key]; name, level, push = p["blast"]; one = plan[key] = dict(blast=base)
        donor = E[name][1]; r = float(c["radius"])
        add("Bullet", base, donor, **STILL | dict(sfxId_Bullet=E[name][0], atkId_Bullet=base, hitRadius=r/2, hitRadiusMax=r, spreadTime=.1, initVellocity=0., maxVellocity=0., minVellocity=0., dist=0.), life=max(.2, .8*(name == "barrel")))
        every = 2 if key == "st_skylance" else 1                                 # the pillar of fire comes with every second tick
        # 6.5 = poise damage of a weapon at 100 percent; the DLL does the real damage, the 20 only make it a hit
        add("AtkParam_Pc", base, 10030001, atkFire=20, atkPhys=0, atkSuperArmor=round(c.get("posture", 100)/100*6.5*every, 2), dmgLevel=level, knockbackDist=push, friendlyTarget=0, selfTarget=0)
        if "with_" in p: one["with"] = [look(base+SLOT["with_"]+k, n, life=.2 if n != "blast_huge" else .3) for k, n in enumerate(p["with_"])]
        if "ring" in p: one["ring"], one["ring_count"] = look(base+SLOT["ring"], p["ring"][0], life=.8), p["ring"][1]
        if "fire" in p: one["fire"] = look(base+SLOT["fire"], p["fire"], life=3., spreadTime=0.)
        if "land" in p: one["land"] = look(base+SLOT["land"], p["land"], life=.2)
        if "shell" in p: one["shell"], one["shell_speed"] = look(base+SLOT["shell"], p["shell"], life=.5, dist=999., initVellocity=SPEED, maxVellocity=SPEED, minVellocity=SPEED, accelInRange=0., accelOutRange=0.), SPEED
    return rows, plan

def check(rows):
    data, version = R.tables(R.DB); bad = []; tab = {n: R.Raw(data[n]) for n in ("Bullet", "AtkParam_Pc")}; code = {n: schema_for(ROOT, "NR", n, version) for n in tab}
    for r in rows:
        have = tab[r["param"]].by_id
        if r["id"] in have: bad.append((r["param"], r["id"], "id taken"))
        if r["copy_from"] not in have: bad.append((r["param"], r["copy_from"], "no such donor")); continue
        donor = code[r["param"]].decode(have[r["copy_from"]][2])
        bad += [(r["param"], r["id"], f"no field {f}") for f in r["set"] if f not in donor]
        row = donor | r["set"]
        if any(row.get(f) for f in ("isHitBothTeam", "friendlyTarget", "selfTarget")): bad.append((r["id"], "could hurt players"))
        if r["param"] == "Bullet":
            back = code["Bullet"].decode(code["Bullet"].encode(row)); bad += [(r["id"], f, back[f], v) for f, v in r["set"].items() if abs(back[f]-v) > 1e-3]
    for n, (fx, bullet, *_ ) in E.items():
        if not (BANK/f"f{fx:09}.fxr").exists(): bad.append((n, fx, "not in the common effects"))
        if bullet:
            b = code["Bullet"].decode(tab["Bullet"].by_id[bullet][2])
            if n not in PATTERN and fx not in (b["sfxId_Bullet"], b["sfxId_Hit"]): bad.append((n, fx, "not the effect of", bullet))
    if len({(r["param"], r["id"]) for r in rows}) != len(rows): bad.append("same id twice")
    return bad

HEAD = "## Native effects (written by strikes; guns uses them for rockets, muzzle flashes and impacts)"
def doc(plan):
    t = [HEAD, "", "Written by tools/nightwatch/strikes/make_native.py from its table; also in nightwatch_fx.json, \"native\". Found in the game's own param tables (Bullet, AssetEnvironmentGeometryParam).",
         "All of them lie in sfxbnd_commoneffects, which is always loaded: nothing to merge. The sound is part of the effect (a sound node with the id below), so it plays by itself; \"-\" = silent.", "",
         "| name | effect (sfx) | sound | found on | radius there | for |", "|---|---|---|---|---|---|"]
    t += [f"| {n} | {fx} | {snd or '-'} | {'Bullet '+str(b)+': ' if b else ''}{who} | {r:g} m | {use} |" for n, (fx, b, who, r, snd, use) in E.items()]
    return "\n".join(t+["", "**How to play them.** Guns: put the effect into your own Bullet rows: `sfxId_Bullet` of the rocket = shell_big or rocket_flame, `HitBulletID` = a blast row copied from the row in \"found on\" with your own",
        "`atkId_Bullet` (a copy in AtkParam_Pc; stock enemy and barrel attacks exist only in AtkParam_Npc), `isHitBothTeam` 0, `spEffectId0-4` -1. Two effects at once (blast + dust): a second bullet as the blast's own `HitBulletID`, life 0.05.",
        "At any world point without a weapon: `callins::native::Spawn(bullet, point, forward, target)` in src/lab/callins_native.hpp (game's own function at RVA 0x35A460 of nightreign.exe 1.3.3, bytes checked before the first call).",
        "**Crownbreaker / Kilnmouth**: blast_large (460000) + dust_medium for the big rocket, barrel (800140) for the small one. Do not use 450633 for a gun: its glow covers the screen.",
        "**Not found**: a native beam from above in amber (1010 is a pale 48 m light shaft that needs 2 s to appear; 450472-450474 is blue; the fire pillars 635742 of c3570 are not in the common effects) and a native camera shake or scorch mark",
        "on a bullet. The beam, the spike's flash, warning rings, the bomb's body, rocket trails and the shake are our own; everything that burns or explodes is native.", "",
        "| strike | bullets (own rows, nightwatch_strike_rows.json) |", "|---|---|"]+[f"| {k} | {json.dumps(v)[1:-1].replace(chr(34), '')} |" for k, v in plan.items()])+"\n"

def main():
    ids, table = (json.loads((DATA/f).read_text(encoding="utf-8")) for f in ("nightwatch_ids.json", "nightwatch_callins.json"))
    rows, plan = build(ids, table["callins"]); bad = check(rows)
    if bad: raise SystemExit("nothing written:\n"+"\n".join(map(str, bad)))
    target = DATA/"nightwatch_fx.json"; fx = json.loads((target if target.exists() else ROOT/"data/nightwatch_fx.json").read_text(encoding="utf-8"))
    for w in sorted((ROOT/"assets/nightwatch/audio").glob("st_*.wav")): fx["sounds"][w.stem] = f"audio/nightwatch/{w.name}"
    fx["native"] = dict(comment="tools/nightwatch/strikes/make_native.py; docs/GUNS_V2.md", effects={n: dict(id=v[0], source=v[2], bullet=v[1], radius=v[3], sound=v[4], use=v[5]) for n, v in E.items()}, strikes=plan)
    target.write_text(json.dumps(fx, indent=1)+"\n", encoding="utf-8")
    (DATA/"nightwatch_strike_rows.json").write_text(json.dumps(dict(comment="for stage_rows.py: append rows; then \"native_rows\": true at the top of nightwatch_callins.json", rows=rows), indent=0)+"\n", encoding="utf-8")
    md = ROOT/"docs/GUNS_V2.md"; text = md.read_text(encoding="utf-8"); at = text.index(HEAD); rest = text[at+len(HEAD):]
    after = rest.find("\n## "); md.write_text(text[:at]+doc(plan)+(rest[after:] if after >= 0 else ""), encoding="utf-8", newline="")
    print(len(rows), "rows,", len(E), "effects, all donors, fields and effect files found ->", DATA)

if __name__ == "__main__": main()
