"""The game's "sub autonomous abilities" (SAA_*: projectiles, explosions, lingering areas, spawners) as flat records.
    lotf_saa.py [regex]     prints them"""
import json, re, sys
from functools import lru_cache
from lotf_extract import OUT
J = OUT / "json"

@lru_cache(None)
def files(): return {p.stem: p for p in J.rglob("SAA_*.json")}

@lru_cache(None)
def props(name):
    """a class's own defaults over those of its parents, subobjects resolved"""
    p = files().get(name)
    if not p: return {}
    d = json.loads(p.read_text(encoding="utf8")); by = {e["Name"]: e for e in d}; cls = next((e for e in d if e["Type"] == "BlueprintGeneratedClass"), {})
    up = re.search(r"'(SAA_\w+?)_C'", (cls.get("SuperStruct") or cls.get("Super") or {}).get("ObjectName", "")); own = next((e.get("Properties", {}) for e in d if e["Name"].startswith("Default__")), {})
    return {"_native": re.sub(r".*'(\w+)'", r"\1", (cls.get("SuperStruct") or cls.get("Super") or {}).get("ObjectName", "")), **(props(up[1]) if up else {}), **own, **({"_native": props(up[1]).get("_native")} if up else {})}


name_of = lambda r: (re.search(r"'(SAA_\w+?)_C'", (r or {}).get("ObjectName", "") or "") or [None, None])[1]
tail = lambda t: str(t or "").rsplit("::", 1)[-1]
MULT = ("Physical", "Holy", "Dark", "Fire", "Magic")

def damage(v):
    """{type: share of the creature's own attack value}, knockback, knock down; None = it does not hurt"""
    d = v.get("damageDef") or {}; m = {x["Key"]["TagName"].rsplit(".", 1)[-1]: x["Value"] for x in d.get("DamagePercentageMultiplier", [])}; mv = d.get("MotionValue", 1.0) or 1.0
    st = [k for k in ("Burn", "Frostbite", "Poison", "Bleed", "Smite", "Wither") if m.get(k)]; m = {k: round(x * mv, 3) for k, x in m.items() if k in MULT and x > 0}
    if not m and not st:   # only a motion value: that share of the plain attack (an explicit "None" behaviour never hurts)
        if "MotionValue" not in d or tail(d.get("DamageDefinitionBehavior", "")) == "None": return None
        m = {"Physical": round(mv, 3)}
    kb = next((x["Value"] for x in d.get("FlatDamage", []) if x["Key"]["TagName"].endswith("KnockbackAmount")), 1.0)
    return {"mult": m, "status": st, "knockback": kb, "down": tail(d.get("PoiseReaction", {}).get("TagName", "")).rsplit(".", 1)[-1] in ("KnockDown", "Faceplant", "LaunchUp")}

def size(v):
    b = v.get("MaxBoxExtent") or v.get("BoxExtent") or {}; r0 = v.get("Radius", 0) or 0; r1 = max(r0, v.get("MaxRadius", 0) or 0) if v.get("bExpandInTime") or v.get("TimeToExpand") else r0
    life, grow = float(v.get("LifeSpan", 0) or 0), float(v.get("TimeToExpand", 0) or 0)
    if grow > life > 0 and r1 > r0: r1 = r0 + (r1 - r0) * life / grow   # gone before it is fully grown
    if tail(v.get("ShapeType")) == "Box" and b: r0 = r1 = max(b.get("Y", 0), min(b.get("X", 0), 4 * b.get("Y", 0)))
    return r0 / 100, r1 / 100

def flatten(name, t=0.0, target=False, depth=0, held=None, seen=()):
    """[record]: kind shot / area / beam; t = seconds after the notify; target = placed at the player"""
    v = props(name); out = []
    if not v or depth > 7 or name in seen: return out
    seen = (*seen, name); life = float(v.get("LifeSpan", 0) or 0); life = min(life, held) if held and life else (held or life); dmg = damage(v); r0, r1 = size(v); proj = v["_native"] == "SAA_ProjectileData"; speed = float(v.get("Speed", 0) or 0) / 100
    speed = max(speed, float(v.get("MaxSpeed", 0) or 0) / 100 if v.get("Acceleration") else 0); long_ = (v.get("HalfHeight", 0) or 0) >= 1500 and proj and tail(v.get("ShapePivot")) == "XAxisBased"
    def kids(*keys): return [(name_of(x.get("SubAutonomousAbilityData")), x["SpawnDefinition"], k) for k in keys for x in (v.get(k) or [])]
    end = [k for k in kids("SpawnOnDestroy", "SpawnOnPhysicalHit", "SpawnOnTimeout", "SpawnOnEffectsApplied", "SpawnOnOverlap") if k[0]]
    base = {"saa": name, "t": round(t, 3), "target": target, "cue": [c.rsplit("AutonomousAbility.", 1)[-1] for c in v.get("GameplayCueTags", []) if isinstance(c, str)]}
    if proj and speed > 0.5 and not long_:
        hit = [r for n, d, k in end for r in flatten(n, 0, False, depth + 1, None, seen) if r["kind"] != "fx"]; g = float(v.get("Gravity", 0) or 0)
        if dmg or hit:
            nxt = [r for r in hit if r["kind"] == "shot"]
            if nxt and speed < 3 and life <= 2: return [{**r, "t": round(t + life + r["t"], 3)} for r in nxt]   # a visual that turns into the real projectile
            boom = max((r for r in hit if r["kind"] == "area"), key=lambda r: (r["life"] < 1.0, r["radius"]), default=None); linger = next((r for r in hit if r["kind"] == "area" and r["life"] >= 1.0), None)
            out.append({**base, "kind": "shot", "damage": dmg or (boom or hit[0])["damage"], "speed": speed, "radius": max(r0, 0.15), "life": life or 5.0, "gravity": g or float(v.get("GravityOutsideAtenuationRange", 0) or 0), "parabola": bool(v.get("bAimToTargetWithParabola")),
                "homing": float(v.get("HomingRotationSpeed", 0) or 0) if v.get("bIsHomingProjectile") else 0.0, "aim": tail(v.get("AimMode")), "blast": boom and boom["radius"], "blast_damage": boom and boom["damage"], "linger": linger, "trail": None})
            for n, d, k in kids("SpawnOnPeriod"):   # what it leaves along its way
                r = next((r for r in flatten(n, 0, False, depth + 1, None, seen) if r["kind"] == "area"), None) if n else None
                if r: out[-1]["trail"] = {**r, "interval_m": round(speed * float(v.get("SpawnOnPeriodInterval", 0.5) or 0.5), 2)}
            return out
    elif long_ and dmg: out.append({**base, "kind": "beam", "damage": dmg, "radius": max(r0, 0.2), "life": life or 1.0, "sweep": float(v.get("RotationSpeed", 0) or 0)})
    elif dmg and v["_native"] != "SAA_SpawnCharacterData" and r1 > 0:
        out.append({**base, "kind": "area", "damage": dmg, "radius": r1, "expand": min(float(v.get("TimeToExpand", 0) or 0), life or 99) if r1 > r0 + 0.3 else 0.0, "life": life or 0.2, "interval": 60.0 if v.get("bOnlyOverlapOncePerActor") else float(v.get("TimeToReApplyDamagePerActor", 0) or v.get("ImmuneTimePerActorAfterDamage", 0) or 60.0)})
    elif base["cue"] and v["_native"] == "SAA_AreaOfEffectData" and not held: out.append({**base, "kind": "fx", "damage": None, "radius": max(r1, 1.0), "life": min(life or 1.0, 6.0)})
    def down(n, d, at):
        n_ = max(1, int(d.get("NumInstancesToSpawn", 1) or 1)); tg = target or tail(d.get("ReferenceActor")) == "Target"; arc = max(d.get("ArcMaxRadius", 0) or 0, d.get("ArcMinRadius", 0) or 0) / 100
        for r in flatten(n, t + at + float(d.get("SpawnDelay", 0) or 0), tg, depth + 1, None, seen): out.append({**r, "count": n_ * r.get("count", 1), "arc": arc or r.get("arc", 0), "spread": d.get("ArcAngle", 360) if n_ > 1 else r.get("spread", 0), "yaw": d["LocalRotationOffset"]["Yaw"] or r.get("yaw", 0), "forward": round((d["LocalOffset"]["X"] or 0) / 100 + r.get("forward", 0), 2), "each": float(d.get("ExtraSpawnDelayByInstance", 0) or 0) or r.get("each", 0)})
    for n, d, k in kids("SpawnOnBeginPlay"):
        if n: down(n, d, 0)
    per = float(v.get("SpawnOnPeriodInterval", 0) or 0)
    if per:
        times = int(v.get("NumberOfPeriodSpawnsBeforeDestroying", 0) or 0) or max(1, int((life or per) / per)); rec = int(v.get("NumRecursiveSpawns", 0) or 0)
        for n, d, k in kids("SpawnOnPeriod"):
            if n:
                before = len(out); down(n, d, 0.0 if v.get("SpawnOnStartFirstPeriod") else per)
                for r in out[before:]: r["repeat"] = [min(times, 40), per]
    if not proj or speed <= 0.5:
        for n, d, k in end:
            if k in ("SpawnOnDestroy", "SpawnOnTimeout"): down(n, d, life)
    return out

def notifies(montage):
    """[(montage time, seconds held or None, SAA name, bone, forward m, condition)]"""
    by = {e["Name"]: e for e in montage}; m = next((e for e in montage if e["Type"] == "AnimMontage"), None); out = []
    for n in (m or {}).get("Properties", {}).get("Notifies", []):
        ref = n.get("NotifyStateClass") or n.get("Notify") or {}; e = by.get(str(ref.get("ObjectName", "")).split(":")[-1].split("'")[-2] if str(ref.get("ObjectName", "")).endswith("'") and ":" not in str(ref.get("ObjectName")) else str(ref.get("ObjectName", "")).split(":")[-1].strip("'"))
        if not e: continue
        v = e.get("Properties", {}); one = [(name_of(v.get("SubAutonomousAbilityData")), v.get("SpawnDefinition") or {})]
        if not one[0][0]: one = [(x, {}) for x in dict.fromkeys(re.findall(r"'(SAA_\w+?)_C'", json.dumps(v)))][:1]
        c = v.get("ConditionalTagSettings") or {}; cond = ((c.get("ConditionalTagToCheck") or {}).get("TagName"), bool(c.get("bCheckIfTagIsNotPresent"))) if c else None
        for s, d in one:
            if s: out.append((n["LinkValue"], n.get("Duration") if n.get("NotifyStateClass") else None, s, d.get("StartBoneName", "root_env"), d, cond, e["Type"]))
    return out

if __name__ == "__main__" and len(sys.argv) > 1 and sys.argv[1] == "-m":   # lotf_saa.py -m key ...: what every montage of a creature spawns
    from lotf_extract import roster
    for k in sys.argv[2:]:
        u = roster()[k]; have = {a["clip"] for a in u["attacks"]}; print("=====", k)
        for p in sorted((J / u["mesh"].rsplit("/", 1)[0]).rglob("*Montage*.json")):
            try: d = json.loads(p.read_text(encoding="utf8"))
            except ValueError: continue
            for t, held, s, bone, sd, cond, typ in notifies(d):
                rec = flatten(s, 0, tail(sd.get("ReferenceActor")) == "Target", 0, held)
                print(f"{p.stem[3:][:46]} @{t:.2f}{'+%.1f' % held if held else ''} {s[4:]} <{bone}>{' IF' + str(cond) if cond else ''}"); 
                for r in rec: print("      ", r["kind"], f"t{r['t']:.2f}", "TARGET" if r["target"] else "", {x: y for x, y in r.items() if x not in ("kind", "t", "target", "saa", "damage", "cue", "linger", "blast_damage", "trail") and y}, (r["damage"] or {}).get("mult"), (r["damage"] or {}).get("status"), "LINGER" if r.get("linger") else "", r["cue"][:1])
elif __name__ == "__main__":
    import collections
    n = collections.Counter(); keys = collections.defaultdict(collections.Counter)
    for k in files():
        v = props(k); n[v.get("_native")] += 1; keys[v.get("_native")].update(list(v))
    if len(sys.argv) < 2:
        print(n)
        for t, c in keys.items(): print("==", t, dict(c.most_common(45)))
    else:
        for k in sorted(files()):
            if re.search(sys.argv[1], k): print(k, json.dumps(props(k))[:2600], "\n")
