"""The abilities of an attack (roster "spawns", from lotf_saa.py) as native Nightreign bullets, timed by the clip's own TAE events.

Motion, radii, fuses, lifetimes and damage shares are the game's. The pictures are Nightreign's own effects from the always loaded
common bank, chosen by element and size (PALETTE); every id is checked against extracted/lotf/common_fxr.json."""
import json, math, re
from lotf_extract import OUT
# element -> shot (flying, hit), big shot, burst by radius, lingering ground by radius, warning before an eruption, stream (lasers, breath)
PALETTE = {
    "holy": dict(shot=(528122, 528123), spear=(621942, 621943), burst=[(2.2, 300184), (3.2, 622015), (5, 525312), (11, 622061), (14.5, 622086), (99, 622093)], linger=[(99, 621934)], warn=621924, stream=(525402, 525404)),
    "dark": dict(shot=(523202, 523203), spear=(523202, 523203), burst=[(2.6, 526278), (4.2, 523804), (8, 462261), (99, 462701)], linger=[(99, 450822)], warn=450820, stream=(450611, 450614)),
    "fire": dict(shot=(450252, 450253), spear=(450252, 450253), big=(647621, 647622), burst=[(3, 647622), (7, 647633), (99, 647662)], linger=[(99, 450012)], warn=450012, stream=(440201, 450253)),
    "poison": dict(shot=(300241, 300243), spear=(300621, 300622), burst=[(99, 300243)], linger=[(99, 440661)], warn=440661, stream=(526322, -1)),
    "blood": dict(shot=(300371, 300372), spear=(440222, 440224), burst=[(2, 300372), (99, 524121)], linger=[(99, 524134)], warn=524134, stream=(530605, -1)),
    "frost": dict(shot=(440531, 440532), spear=(440531, 440532), burst=[(99, 300162)], linger=[(99, 440651)], warn=440651, stream=(523882, -1)),
    "physical": dict(shot=(530132, 530133), spear=(440781, 440782), burst=[(2.6, 461625), (4.2, 690001), (7, 690006), (99, 690011)], linger=[(99, 461625)], warn=461625, stream=(530132, 530133)),
}
STAT = {"Physical": "AttackPhysical", "Holy": "AttackHoly", "Dark": "AttackDark", "Fire": "AttackFire", "Magic": "AttackHoly"}
size = lambda table, r: next(i for lim, i in table if r <= lim)

def element(r):
    d = r["damage"] or {}; m, st, n = d.get("mult") or {}, d.get("status") or [], r["saa"] + " ".join(r.get("cue") or [])
    if re.search("Blood(?!y(Spear|Dive))|Vomit", n) or "Bleed" in st and not m.get("Holy", 0) > 0.5: return "blood"
    if "Poison" in st or re.search("Poison|Toxic|Spit", n): return "poison"
    if re.search("Javelin", n) and "Frostbite" in st: return "frost"
    best = max((k for k in m if k != "Physical"), key=lambda k: m[k], default=None)
    if best and m[best] >= 0.4 * m.get("Physical", 0): return {"Holy": "holy", "Dark": "dark", "Fire": "fire"}.get(best, "holy")
    if m: return "physical"
    return "holy" if re.search("Radiant|Holy|Pieta|Chastener|Bell", n) else "dark" if re.search("Umbral", n) else "fire" if re.search("Fire|Lava|Rhogar|Lamp", n) else "physical"

def amount(d, stats, factor):
    """share x the creature's own attack values; status-only hits get a small bite, one ability never more than four blows"""
    base = max(stats.get(STAT[k], 0) for k in ("Physical", "Holy", "Dark", "Fire")); v = sum(x * (stats.get(STAT[k], 0) or base) for k, x in (d.get("mult") or {}).items()) or 0.15 * base
    return max(1, round(min(v, 4 * base) * factor))

def add(attack, cfg, stats, judge, place, sources, events, cid, length, reuse):
    """appends to sources / events; returns the next free judge. place(bone, offset cm) -> dummy id. reuse: judges shared by equal releases"""
    ws = cfg.get("scale", 1.0); fxr = set(json.loads((OUT / "common_fxr.json").read_text())); fac = cfg["damage_scale"] * attack.get("damage_factor", 1.0)
    ok = lambda i: i if i in fxr else -1
    def new(rec, **src):
        nonlocal judge
        j = judge; judge += 1; el = element(rec); d = rec["damage"] or {}
        sources.append({"judge": j, "state": f"{cfg['name']} {rec['saa'][4:]}", "fields": {}, "projectile": f"{rec['saa'][4:]}", "element": {"fire": "fire", "holy": "magic", "dark": "magic", "frost": "magic"}.get(el, "physical"),
                        "knockback": round(min(4.0, max(0.5, d.get("knockback", 1.0))), 2), **({"dmg_level": 3} if d.get("down") else {}), **src}); return j
    def linger(rec):
        r = max(0.6, rec["radius"] * ws); return new(rec, kind="projectile", speed=1.0, damage=amount(rec["damage"], stats, fac * (0.5 if (rec["damage"].get("mult")) else 1.0)), sun={"life": round(min(rec["life"], 10.0), 2), "radius": r, "interval": max(0.7, rec["interval"] if rec["interval"] < 30 else 0.7)},
                                                     fx_bullet=ok(size(PALETTE[element(rec)]["linger"], r)), spell={"kind": "linger"})
    for s in attack.get("spawns", []):
        el = element(s); pal = PALETTE[el]; r = s["radius"] * ws; off = list(s["offset"]); rep = s.get("repeat") or [1, 0]; n, gap = max(rep[0], 1), rep[1]
        if s.get("forward"): off[0] += s["forward"] * 100
        if s["kind"] == "area" and "Charge_Hitbox" in s["saa"]: r += 1.0   # the bodies stop each other 2-3 m apart: the source's own radius ends just short
        if s["bone"].lower() == "root_env" and s["kind"] in ("shot", "beam"): off[2] = max(off[2], 110.0 / ws)
        key = (s["saa"], s["kind"], s["bone"], tuple(off), s["target"], s["t"] if s["target"] else 0); at = [s["at"] + i * gap for i in range(n)]
        if gap and gap < 0.15 and s["kind"] == "area": at = [s["at"] + i * 0.3 for i in range(max(1, int(n * gap / 0.3)))]   # a breath: a cloud every 0.3 s
        if s["kind"] == "beam": at = [s["at"] + i * 0.1 for i in range(max(1, int(s["life"] / 0.1)))]
        if key not in reuse:
            did = place(s["bone"], off)
            if s["kind"] == "fx": j = new(s, kind="telegraph", life=s["life"], fx_bullet=ok(size(pal["burst"], max(r, cfg.get("fx_radius", 0)))), spell={"kind": "fx"})
            elif s["kind"] == "beam":
                a, b = pal["stream"]; j = new(s, kind="projectile", speed=70.0, range=40, damage=max(1, amount(s["damage"], stats, fac) // 3), fx_bullet=ok(a), fx_hit=ok(b), spell={"kind": "shot", "life": 0.6, "radius": max(0.35, r), "speed": 70.0})
            elif s["kind"] == "shot":
                spear = bool(re.search("Javelin|Spear", s["saa"])); a, b = pal["spear"] if spear else pal["big"] if "big" in pal and s["radius"] >= 0.6 else pal["shot"]; breath = s["life"] < 0.5
                if breath: a, b = pal["stream"]
                lob = (s["parabola"] or s["gravity"] >= 1.0) and not s["homing"]; blast = s["blast"] and s["blast"] * ws; k = linger(s["linger"]) if s.get("linger") and s["linger"]["damage"] else None
                if blast and blast > 1.5: b = size(pal["burst"], blast)
                if s["radius"] >= 4: b = pal["shot"][1]   # five big explosions at once would white out the screen
                j = new(s, kind="projectile", speed=max(6.0, s["speed"]), range=60, damage=amount(s["damage"], stats, fac), **({"blast": blast} if blast and blast > 0.5 else {}), **({"homing": min(200, round(s["homing"]))} if s["homing"] > 0 else {}), **({"fan": [5, 24]} if s["radius"] >= 4 else {}),   # a wall as wide as this is flown as a row of five
                        fx_bullet=ok(a), fx_hit=ok(b), spell={"kind": "shot", "life": min(10.0, s["life"]), "radius": min(2.5, max(0.3, s["radius"])), "lob": lob, "then": k, "speed": max(4.0, s["speed"])})
            elif s["target"]:
                burst = s["life"] < 1.0; fuse = max(0.4, s["t"])
                if burst: j = new(s, kind="projectile", speed=1.0, damage=amount(s["damage"], stats, fac), at_target=True, fuse=fuse, blast=max(1.2, r), fx_bullet=ok(pal["warn"]), fx_hit=ok(size(pal["burst"], r)), spell={"kind": "eruption", "scatter": 3.0 if n > 1 else 0.0})
                else: j = None   # the pool an eruption leaves: hung onto it below
                if j is None:
                    prev = next((reuse[k_] for k_ in reversed(list(reuse)) if k_[4] and k_[2] == s["bone"] and reuse[k_] is not None), None); src = next((x for x in sources if x["judge"] == prev), None)
                    if src and not src["spell"].get("then"): src["spell"]["then"] = linger(s)
            else:
                life = max(s["expand"], 0.1) if s["expand"] else min(s["life"], 10.0); short = life < 1.0 or s["expand"]
                j = new(s, kind="projectile", speed=1.0, damage=amount(s["damage"], stats, fac * (0.5 if not short and s["interval"] < 2 else 1.0)), sun={"life": round(life, 3), "radius": max(0.8, r), "interval": max(0.7, s["interval"])},
                        fx_bullet=ok(size(pal["burst"] if short else pal["linger"], r)), spell={"kind": "burst" if short else "linger", "expand": s["expand"], "radius": r, "follow": bool(re.search("Charge|Breath|WeaponHitbox", s["saa"]))})
                if re.search("Hitbox", s["saa"]) and not s.get("cue"): next(x for x in sources if x["judge"] == j)["fx_bullet"] = -1   # an invisible body volume in the game too
            reuse[key] = j; place.of[j] = did
        j = reuse[key]
        if j is None: continue
        for t in at:
            if t < length - 0.03: events.setdefault(cid, []).append({"type": 2, "start": round(t, 4), "end": round(t + 0.05, 4), "set": [{"offset": 0, "i32": place.of[j]}, {"offset": 8, "i32": j}]})
        print(f"  {attack['clip']}: {at[0]:.2f} s x{len(at)} {s['kind']} {s['saa'][4:]} {el} r{r:.1f}{' at the player +%.1f s' % s['t'] if s['target'] else ''}")
    return judge

def finish(rows, sources):
    """what param_rows has no field for: growth, lobbing, pools left behind, effects that play out"""
    by = {r["id"] % 1000: r for r in rows if r["param"] == "Bullet" and r["id"] >= 600000000 and r["id"] < 700000000}
    for s in sources:
        p = s.get("spell")
        if not p or p["kind"] == "fx": continue
        b = by[s["judge"]]["set"]; child = by.get(s["judge"] + 500); child = child and child["set"]
        if p["kind"] == "shot":
            v = round(p["speed"], 2)   # the game's own metres per second; param_rows applies a RoR2 factor
            b.update(initVellocity=v, maxVellocity=v, minVellocity=v, life=round(p["life"], 2), dist=round(min(80.0, v * p["life"]), 1), hitRadius=round(p["radius"], 2))
            if p.get("lob"):   # the game's own lobbing needs a target, which a DLL-driven enemy has not (12-26: never hit): a fast throw that sinks 1 m in 16 m
                w = max(16.0, v); b.update(initVellocity=w, maxVellocity=w, minVellocity=w, gravityInRange=2, gravityOutRange=2, homingAngle=0, hormingStopRange=0, dist=99999)
            if child: child["life"] = 0.2
        elif p["kind"] == "burst":
            b.update(bulletSfxDeleteType_byLifeDead=0)   # a one-shot effect plays to its end
            if p["expand"]: b.update(hitRadius=0.5, hitRadiusMax=round(p["radius"], 2), spreadTime=round(p["expand"], 3))
            if p.get("follow"): b.update(FollowType=2)
        elif p["kind"] == "linger" and p.get("follow"): b.update(FollowType=2)
        elif p["kind"] == "eruption" and p["scatter"]: b.update(randomCreateRadius=p["scatter"])
        if p.get("then") is not None:
            t = by[p["then"]]["id"]; host = child or b
            if child: host.update(intervalCreateBulletId=t, intervalCreateWaitTime=0.05, intervalCreateTimeMin=60, intervalCreateTimeMax=60)
            else: host["HitBulletID"] = t
