"""Damage per second, hardest hit and poise damage of every imported weapon against Nightreign's own -> table, and an error for outliers.

    tools/.venv/Scripts/python.exe tools/daybreak/weapon_balance.py [--staged] [--no-fail]

Reads the SOURCES (weapon_model.py, data/weapons, tools/weapons/block and viking stage.py, tools/nightwatch/data), so it can run before the build chain.
--staged takes the Monster Hunter table of the last build instead and says where the built weapon rows differ from the sources.

Measured: attack chains, hits, motion values, times until the next attack (the game's own animation events and rows; the last staged animations for ours),
base attack, growth of hero 10000 by level and by upgrade. Modelled: every hit lands, one target, no stamina, enemy defence ignored; the best loop of a
Monster Hunter weapon (weapon_model.best_loop); swords swung at Minecraft's full strength; tridents thrown from 8 m. Our own code
takes Monster Hunter, gun and throw damage straight off the enemy's health, while a native hit first loses part of itself to the enemy's defence:
their written damage is therefore NATIVE_SHARE of what this table shows."""
import json
import math
import statistics
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "tools/daybreak"), str(ROOT / "tools/weapons"), str(ROOT / "tools/weapons/block"), str(ROOT / "tools/nightwatch/data")]
sys.stdout.reconfigure(encoding="utf-8")
import regulation as R  # noqa: E402
import mhw_bowgun_rows  # noqa: E402
import weapon_mhw  # noqa: E402
import weapon_model as M  # noqa: E402
from loot_damage import DONORS, lerp  # noqa: E402
from param_codec import schema_for  # noqa: E402
from weapons_common import DB, OUT, binder  # noqa: E402
from weapons_player import dump_tae  # noqa: E402

WORK = ROOT / "extracted/daybreak/balance"
LEAD = ROOT / "extracted/daybreak/lead"
TIER = ("common", "uncommon", "epic", "legendary")
LEVELS = (1, 8, 15)
# family: (lowest, highest) sustained damage x its reference. Guns: by rarity
BAND = {"melee": (1.0, 1.3), "bow": (0.8, 1.15), "crossbow": (0.8, 1.15), "bowgun": (0.8, 1.1), "gun": {2: (1.0, 1.3), 3: (1.0, 1.5)}}
BEST = 1.75       # best loop of a melee weapon / its plain use, x the class; best ammo of a bowgun: AMMO
AMMO = 1.45
POISE = 2.5       # poise damage per second x the class
BURST = {"melee": 4.5, "bow": 1.4, "crossbow": 3.2, "bowgun": 4.5, "gun": 4.5}  # hardest single hit x the hardest hit of the class (guns, bowguns: of colossal swords)


# The strikes are not measured and never count as outliers: each is used up by one call, and the owner asked for them to do a very large amount of
# damage (2026-12-26). Their numbers are set apart from this check.
EXEMPT = ("st_skylance", "st_titan", "st_marching", "st_judgement", "st_ironrain", "st_widowbell", "st_scatter", "st_talon")


class Game:
    def __init__(self, folder):
        self.data, self.version = R.tables(folder)
        self.raw, self.memo = {}, {}

    def row(self, name, i):
        if (name, i) not in self.memo:
            if name not in self.raw:
                self.raw[name] = (R.Raw(self.data[name]).by_id, schema_for(ROOT, "NR", name, self.version))
            r = self.raw[name][0].get(i)
            self.memo[name, i] = r and self.raw[name][1].decode(r[2])
        return self.memo[name, i]

    def ids(self, name):
        self.row(name, 0)
        return self.raw[name][0]

    def growth(self, stat, lv):
        g = self.row("CalcCorrectGraph", 0)
        curve = [(g[f"stageMaxVal{i}"], g[f"stageMaxGrowVal{i}"]) for i in range(5)]
        return lerp(curve, lerp([(r["totalLevel"], r[stat]) for r in (self.row("HeroStatusParam", 10000 + i) for i in range(4))], lv)) / 10000

    def attack(self, w, lv, up=0, base=None):
        """attack rating of all elements; base = another base attack (what the source says)"""
        r = self.row("ReinforceParamWeapon", w["reinforceTypeId"] + up)
        phys = (w["attackBasePhysics"] if base is None else base) * r["physicsAtkRate"]
        other = sum(w["attackBase" + k] * r[f + "AtkRate"] for k, f in (("Magic", "magic"), ("Fire", "fire"), ("Thunder", "thunder"), ("Dark", "dark")))
        return (phys + other) * (1 + w["correctStrength"] * r["correctStrengthRate"] * self.growth("statStrength", lv)
                                 + w["correctAgility"] * r["correctAgilityRate"] * self.growth("statDexterity", lv))

    def hit(self, w, judge):
        """(damage in % of the attack, poise damage) of one hit"""
        v = w["behaviorVariationId"]
        b = next((b for b in (self.row("BehaviorParam_PC", 100000000 + x * 1000 + judge) for x in (v, v // 100 * 100)) if b), None)
        if not b or b["refType"] == 2:
            return 0, 0
        ref = b["refId"] if b["refType"] == 0 else (self.row("Bullet", b["refId"]) or {}).get("atkId_Bullet", -1)
        a = self.row("AtkParam_Pc", ref)
        return (a["atkPhysCorrection"], w["saWeaponDamage"] * a["atkSuperArmorCorrection"] / 100) if a else (0, 0)


_dumps = {}


def events(anibnd, section, name):
    """animations of a class or section, read once per version of the file"""
    key = (str(anibnd), section)
    if key not in _dumps:
        if str(anibnd) not in _dumps:
            _dumps[str(anibnd)] = {e.name: bytes(e.data) for e in binder(anibnd).entries if e.name.endswith(".tae")}
        d = WORK / "tae" / name
        d.mkdir(parents=True, exist_ok=True)
        f, raw = d / f"a{section}.tae", _dumps[str(anibnd)].get(f"a{section}.tae")
        if raw is None:
            raise SystemExit(f"{anibnd}: no a{section}.tae")
        if f.exists() and f.read_bytes() == raw and f.with_suffix(".json").exists():
            _dumps[key] = {a["id"]: a for a in json.loads(f.with_suffix(".json").read_text(encoding="utf-8-sig"))}
        else:
            f.write_bytes(raw)
            _dumps[key] = dump_tae(f)
    return _dumps[key]


def chain(anims, ids=range(30000, 30060, 10)):
    """[(judges, seconds until the next attack)] of the plain attack, the last one with its recovery: as native_dps.py"""
    steps = []
    for i in ids:
        ev = anims.get(i, {}).get("events") or []
        hits = [e for e in ev if e["type"] == 1]
        if not hits:
            break
        at = lambda t: [e["start"] for e in ev if e["type"] == 0 and e["params"]["Jump Table ID"].startswith(t) and e["start"] > hits[0]["start"]]  # noqa: E731,B023
        can, free = at("115("), at("4(")
        can, free = can or free or at("11("), free or can or at("11(")   # our last blows of a chain only end when the player may walk
        if not can:
            break
        steps.append((sorted({int(e["params"]["Behavior Judge ID"]) for e in hits}), min(can), min(free)))
    return [(s[0], s[1] if n < len(steps) - 1 else s[2]) for n, s in enumerate(steps)]


class Native:
    """medians of Nightreign's own weapons of a class and rarity"""
    def __init__(self, g):
        self.g, self.d, self.memo = g, M.native(), {}
        self.of = {}
        for i in g.ids("EquipParamWeapon"):
            if 1000000 <= i < 50000000 and i % 10000 == 0 and (w := g.row("EquipParamWeapon", i))["attackBasePhysics"]:
                self.of.setdefault((w["wepmotionCategory"], w["rarity"]), []).append(w)

    def grown(self, tier, lv, up):  # growth by upgrades, the same for every native weapon of a rarity (greataxe)
        w = self.g.row("EquipParamWeapon", DONORS[tier])
        return self.g.attack(w, lv, up) / self.g.attack(w, lv)

    def rate(self, cls, tier, lv, up=0):
        """smoothed over the rarities (weapon_model.class_share); cls 0 = mean of the melee classes"""
        share = M.melee_share(self.d) if not cls else M.class_share(cls, self.d)
        axe = self.d[str(tier)]["32"][1][lv - 1]
        return share * axe * self.grown(tier, lv, up)

    def attack(self, cls, tier, lv, up=0):
        """median attack of a class, smoothed over the rarities as in class_share(): some rarities have one or no native bow or crossbow"""
        if (cls, lv, up) not in self.memo:
            axe = lambda t, u=0: self.g.attack(self.g.row("EquipParamWeapon", DONORS[t]), lv, u)  # noqa: E731
            self.memo[cls, lv, up] = statistics.geometric_mean([statistics.median(self.g.attack(w, lv) for w in self.of[cls, t]) / axe(t) for t in range(4) if (cls, t) in self.of])
        w = self.g.row("EquipParamWeapon", DONORS[tier])
        return self.memo[cls, lv, up] * self.g.attack(w, lv) * self.grown(tier, 1, up)

    def biggest(self, cls, tier):
        """(hardest hit, poise per second) without upgrades at level 1"""
        if (cls, tier) not in self.memo:
            own = self.of.get((cls, tier)) or self.of.get((cls, tier - 1))
            steps = chain(events(DB / "chr/c0000.anibnd.dcx", cls, "native"))
            hard = [max(self.g.hit(w, j)[0] for j in range(0, 200, 5)) * self.g.attack(w, 1) / 100 for w in own]
            poise = [sum(self.g.hit(w, j)[1] for s in steps for j in s[0]) / sum(s[1] for s in steps) for w in own]
            self.memo[cls, tier] = statistics.median(hard), statistics.median(poise)
        return self.memo[cls, tier]


def line(key, name, family, tier, cls, dps, burst, poise, ref, best=1.0, note="", ups=None):
    """dps(level, upgrade) of plain use, ref(level, upgrade), burst(level 1), poise per second as a multiple of the class"""
    return dict(key=key, name=name, family=family, tier=tier, cls=cls, dps=dps, burst=burst, poise=poise, ref=ref, best=best, note=note)


def gun_poise(g, w, gun, rates):
    """poise damage per second of the ammo type that does the most"""
    sa = g.row("EquipParamWeapon", w["id"])["saWeaponDamage"]
    return max(sa * mhw_bowgun_rows.shot_poise(a["mv"]) / 100 * rates[a["key"]] / a["mv"] for a in gun["ammo"] if a["key"] in rates)


def mhw(g, n, staged):
    out, table = [], json.loads((OUT / "root/data/weapons/daybreak_damage.json").read_text()) if staged else None
    variants = json.loads((ROOT / "data/weapons/variants.json").read_text(encoding="utf-8"))["weapons"]
    colossal = lambda t: n.biggest(26, t)  # noqa: E731
    def factor(wid, k, t):  # HP per motion value
        axe = lambda lv, up: n.d[str(t)]["32"][1][lv - 1] * n.grown(t, lv, up)  # noqa: E731
        s = M.NATIVE_SHARE  # shown before defence, like the native ones
        return (lambda lv, up=0: table[str(wid)][up][lv - 1] / s) if staged else (lambda lv, up=0: k * axe(lv, up) / s)
    for p in weapon_mhw.datafiles():
        m, w = M.melee(p, n.d), json.loads(p.read_text(encoding="utf-8"))["weapon"]
        cls, middle = M.CLASS_OF[m["name"]], math.sqrt(m["neutral"] * m["best"])
        top = max(max(v) if isinstance(v, list) else v for v in w["motion_values"].values()) * M.bonus(p.stem)
        row = g.row("EquipParamWeapon", w["id"])
        poise = 12 / 6.5 * row["saWeaponDamage"] * len(m["hits"]) / m["seconds"]  # every hit is a copy of a native one with 185 % poise damage
        for wid, name, t in [(w["id"], w["name"], 0)] + [(v["id"], v["name"], sum(v["mhw"]["rarity"] > x for x in (3, 6, 10))) for v in variants if v["class"] == m["name"]]:
            f = factor(wid, m["target"] / m["neutral"], t)
            out.append(line(p.stem, name, "melee", t, cls, lambda lv, up=0, f=f, k=middle: f(lv, up) * k, top * f(1) / n.biggest(cls, t)[0], poise / n.biggest(cls, t)[1],
                            lambda lv, up=0, t=t, c=cls: n.rate(c, t, lv, up), math.sqrt(m["best"] / m["neutral"]), f"{m['name']}: plain {m['neutral']/middle:.2f}, best {m['best']/middle:.2f} of this"))
    for p in sorted((ROOT / "data/weapons").glob("mhw_?bg.json")):
        j = json.loads(p.read_text(encoding="utf-8"))
        w, gun = j["weapon"], j["gun"]
        for wid, name, rarity, clips, special in [(w["id"], w["name"], 1, None, gun["special"])] + [(v["id"], v["name"], v["mhw"]["rarity"], v["clips"], v["special"]) for v in j["variants"]]:
            t, rates = sum(rarity > x for x in (3, 6, 10)), M.gun_rates(gun, clips)
            f, s = factor(wid, M.gun_factor(w["class"], rates, n.d), t), gun["specials"][special]
            top = max([s["mv"]] + [a["mv"] for a in gun["ammo"] if a["key"] in rates])
            out.append(line(p.stem, name, "bowgun", t, 0, lambda lv, up=0, f=f, r=statistics.mean(rates.values()): f(lv, up) * r, top * f(1) / colossal(t)[0],
                            gun_poise(g, w, gun, rates) / colossal(t)[1], lambda lv, up=0, t=t: n.rate(0, t, lv, up), max(rates.values()) / statistics.mean(rates.values()),
                            "ammo " + ", ".join(f"{k} {r/statistics.mean(rates.values()):.2f}" for k, r in rates.items())))
    return out


def flight(away, loyalty=3, tick=0.05):
    """seconds from the hand to a body `away` metres off and back (src/lab/trident.hpp)"""
    at, v, t = 0.0, 2.5, 0.0
    while at < away:
        at, v, t = at + v, v * 0.99, t + tick
    at, v = away, -0.01 * v
    while at >= 1.1 and abs(v) < at:
        v = v * 0.95 - 0.05 * loyalty
        at, t = at + v, t + tick
    return t


def block(g, n, diffs):
    import importlib.util
    def load(name, path):
        spec = importlib.util.spec_from_file_location(name, path)
        m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(m)
        return m
    B = load("block_stage", ROOT / "tools/weapons/block/stage.py")
    ani, out = OUT / "files/chr/c0000.anibnd.dcx", []
    index = [k for k, *_ in B.ITEMS]
    def row(wid, base):
        w = g.row("EquipParamWeapon", wid)
        if w["attackBasePhysics"] != base:
            diffs.append(f"{wid}: built attack {w['attackBasePhysics']}, source {base}")
        return w
    for key, (name, t, attack) in B.SWORDS.items():
        w = row(92710000 + index.index(key) * 10000, attack)
        rate = max((0.2 + 0.8 * min(1, (x / 100 + 0.025) * 1.6) ** 2) / (x / 100) for x in range(34, 80))  # mc_sword.hpp, the best rhythm
        mv, poise = g.hit(w, 0)
        out.append(line(key, name, "melee", t, 23, lambda lv, up=0, w=w, a=attack, k=mv / 100 * rate: g.attack(w, lv, up, a) * k, 1.5 * mv / 100 * g.attack(w, 1, 0, attack) / n.biggest(23, t)[0],
                        poise * rate / n.biggest(23, t)[1], lambda lv, up=0, t=t: n.rate(23, t, lv, up), 1, "critical hits x 1.5 cost a jump each; sweep 1/4-1/8 on others"))
    for key, (name, t, attack) in B.BOWS.items():
        w = row(92710000 + index.index(key) * 10000, attack)
        out.append(line(key, name, "bow", t, 44, lambda lv, up=0, w=w, a=attack: g.attack(w, lv, up, a), g.attack(w, 1, 0, attack) / n.attack(44, t, 1), 1.0, lambda lv, up=0, t=t: n.attack(44, t, lv, up), 1, "native bow clips and arrows"))
    shot, loaded = 1.333, 0.667   # native: 0.67 s after the shot and 0.67 s of loading (a46 37000, 37030); Quick Charge speeds up the loading
    for key, (name, t, attack, bolts, _, speed) in B.CROSSBOWS.items():
        w = row(92710000 + index.index(key) * 10000, attack)
        hits = 2 if bolts == 3 else 1                      # of a fan of three, two meet an ordinary enemy; all three a large or a near one
        k = hits * shot / (shot - loaded + loaded / speed)
        out.append(line(key, name, "crossbow", t, 46, lambda lv, up=0, w=w, a=attack, k=k: g.attack(w, lv, up, a) * k, g.attack(w, 1, 0, attack) * bolts / n.attack(46, t, 1), k, lambda lv, up=0, t=t: n.attack(46, t, lv, up), bolts / hits,
                        "three bolts, two of them hit (best: all)" if bolts > 1 else f"x{k:.2f} by loading speed"))
    steps = chain(events(ani, B.TRIDENT_CLASS, "ours"))
    for key, (name, t, attack, throw, _) in B.TRIDENTS.items():
        w = row(92710000 + index.index(key) * 10000, attack)
        hits = [g.hit(w, j) for s in steps for j in s[0]]
        seconds = sum(s[1] for s in steps)
        curve = json.loads((ROOT / "data/weapons/nw_gravebloom.json").read_text(encoding="utf-8"))["level_curve"]
        cycle = 0.34 + flight(8) + 0.1                        # tapped throw, out and back, a moment for the next press
        thrown = lambda lv, up=0, a=throw, u=B.THROW_UP[t]: a * u[up] * curve[lv - 1] / cycle  # noqa: E731
        stab = lambda lv, up=0, w=w, a=attack, k=sum(h[0] for h in hits) / 100 / seconds: g.attack(w, lv, up, a) * k  # noqa: E731
        out.append(line(key, name, "melee", t, 36, stab, max(max(h[0] for h in hits) * g.attack(w, 1, 0, attack) / 100, throw * curve[0]) / n.biggest(36, t)[0],
                        sum(h[1] for h in hits) / seconds / n.biggest(36, t)[1], lambda lv, up=0, t=t: n.rate(36, t, lv, up), 1, "stabs"))
        out.append(line(key, name + " THROWN", "bow", t, 36, thrown, throw * curve[0] / n.biggest(36, t)[0], 0, lambda lv, up=0, t=t: n.rate(36, t, lv, up), 1, f"every {cycle:.2f} s from 8 m; upgrades need the gunner.cpp patch"))
    V = load("viking_stage", ROOT / "tools/weapons/viking/stage.py")
    for i, x in enumerate(V.ITEMS, V.FIRST):
        w, t = row(92710000 + i * 10000, x["attack"]), x["rarity"]
        if w["wepmotionCategory"] == 44:
            out.append(line(x["key"], x["name"], "bow", t, 44, lambda lv, up=0, w=w, a=x["attack"]: g.attack(w, lv, up, a), g.attack(w, 1, 0, x["attack"]) / n.attack(44, t, 1), 1.0, lambda lv, up=0, t=t: n.attack(44, t, lv, up), 1, "native bow clips, poison"))
            continue
        moves = V.moves
        k = moves.KEYS[x["key"]]
        cls, section, _, _ = moves.SETS[k]
        hits, judge = moves.HITS[k], {v: a for a, v in moves.J.items()}
        steps = chain(events(ani, section, "ours"))
        plain = [hits[judge[j]] for s in steps for j in s[0]]
        seconds = sum(s[1] for s in steps)
        power = lambda h: h["power"] / 100  # noqa: E731
        poise = lambda h, j: w["saWeaponDamage"] * h["poise"] / 100 if h["poise"] else g.hit(w, j)[1]  # noqa: E731
        out.append(line(x["key"], x["name"], "melee", t, cls, lambda lv, up=0, w=w, a=x["attack"], r=sum(map(power, plain)) / seconds: g.attack(w, lv, up, a) * r,
                        max(map(power, hits.values())) * g.attack(w, 1, 0, x["attack"]) / n.biggest(cls, t)[0],
                        sum(poise(h, j) for h, j in zip(plain, (j for s in steps for j in s[0]))) / seconds / n.biggest(cls, t)[1],
                        lambda lv, up=0, t=t, c=cls: n.rate(c, t, lv, up), 1, f"chain of {len(steps)} in {seconds:.2f} s"))
    return out


def guns(g, n):
    sys.argv += ["--data", "data"]     # place.py: the live files
    import make_weapons as G
    out = []
    for p in sorted((ROOT / "data/weapons").glob("*.json")):
        if p.name[:3] not in ("nw_", "ar_") or p.stem in EXEMPT:
            continue
        d = json.loads(p.read_text(encoding="utf-8"))
        t, ratio = d["tier"], G.GUNS[p.stem]["ratio"]
        one, sec = d["damage"] * d["pellets"], G.cycle(p.stem, G.GUNS[p.stem])
        k = ratio * n.d[str(t)]["32"][1][14] * M.melee_share(n.d) / (one * d["clip"] / sec)   # the source's ratio, not the last written file
        dps = lambda lv, up=0, d=d, k=one * d["clip"] / sec * k: k * d["level_curve"][lv - 1] * d["upgrade_factor"][up]  # noqa: E731
        w = g.row("EquipParamWeapon", d["weapon"]["id"])
        poise = w["saWeaponDamage"] * d["native"]["posture"] / 100 * d["pellets"] * d["clip"] / sec
        out.append(line(p.stem, d["name"], "gun", t, 0, dps, one * k * d["level_curve"][0] / n.biggest(26, t)[0], poise / n.biggest(26, t)[1], lambda lv, up=0, t=t: n.rate(0, t, lv, up), 1, d["role"]))
    return out


def main():
    staged = "--staged" in sys.argv
    g = Game(LEAD)
    n, diffs = Native(g), []
    rows = mhw(g, n, staged) + block(g, n, diffs) + guns(g, n)
    bad = []
    for family in ("melee", "bow", "crossbow", "bowgun", "gun"):
        print(f"\n{family}\n{'weapon':34} {'rarity':9} {'HP/s +0 at level 1 / 8 / 15':28} {'fully upgraded, 1 / 15':22} {'x class':>13} {'best':>5} {'burst':>5} {'poise':>5}  note")
        for r in sorted((r for r in rows if r["family"] == family), key=lambda r: (r["cls"], r["tier"], r["name"])):
            t, last = r["tier"], 3 - r["tier"]
            x = [r["dps"](lv, up) / r["ref"](lv, up) for lv in LEVELS for up in (0, last)]
            lo, hi = BAND[family] if family != "gun" else BAND[family][t]
            low, high = min(x), max(x)
            why = [f"x class {low:.2f}-{high:.2f}, allowed {lo}-{hi}"] * (low < lo * 0.97 or high > hi * 1.03)
            top = high * r["best"]
            limit = {"melee": BEST, "bowgun": AMMO}.get(family, 9)
            why += [f"best {top:.2f} > {limit}"] * (top > limit) + [f"burst {r['burst']:.2f} > {BURST[family]}"] * (r["burst"] > BURST[family])
            why += [f"poise {r['poise']:.2f} > {POISE}"] * (r["poise"] > POISE)
            up = "" if not last else f"{r['dps'](1, last):7.0f} / {r['dps'](15, last):5.0f}"
            print(f"{r['name'][:34]:34} {TIER[t]:9} {' / '.join(f'{r['dps'](lv):6.0f}' for lv in LEVELS):28} {up:22} {low:6.2f}-{high:5.2f} {top:6.2f} {r['burst']:5.2f} {r['poise']:5.2f}  {r['note']}" + ("   <-- " + "; ".join(why) if why else ""))
            bad += [f"{r['name']}: {w}" for w in why]
    # a higher rarity of the same family is better
    group = {}
    for r in rows:
        f = r["key"].split("_")[0] + "_" + (r["key"].split("_")[1] if r["key"].startswith("mc_") else r["key"]) if not r["key"].startswith("mc_vh") else r["key"]
        group.setdefault((f, "THROWN" in r["name"]), {}).setdefault(r["tier"], []).append(r)
    for (f, _), tiers in group.items():
        for a, b in zip(sorted(tiers), sorted(tiers)[1:]):
            for lv in LEVELS:
                if max(r["dps"](lv) for r in tiers[a]) >= min(r["dps"](lv) for r in tiers[b]):
                    bad.append(f"{f}: a {TIER[a]} one beats a {TIER[b]} one at level {lv}")
    if diffs:
        print("\nbuilt rows older than the sources (build chain needed):", *diffs, sep="\n  ")
    print(f"\n{len(rows)} lines, {len(bad)} problems", *bad, sep="\n  ")
    if bad and "--no-fail" not in sys.argv:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
