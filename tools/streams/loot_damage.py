"""Damage tables of the Monster Hunter melee weapons, from the native one-hand greataxe R1 and the class targets of weapon_model.py."""
import json
from math import floor

from weapons_common import DB, WORK, binder
from weapons_player import dump_tae
import weapon_mhw

DONORS = (15000000, 15020000, 15120000, 15040000)
TIERS = ("Common", "Uncommon", "Rare", "Legendary")


def require(ok, detail):
    if not ok:
        raise ValueError(f"weapon loot: {detail}")


def lerp(points, x):
    for (a, y), (b, z) in zip(points, points[1:]):
        if a <= x <= b:
            return y + (x-a) * (z-y) / (b-a)
    raise ValueError(f"{x} outside {points}")


def native(db, game):
    # Time until the next legal attack, including the finisher's recovery.
    path = WORK / "loot32.tae"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(next(e.data for e in binder(DB/"chr/c0000.anibnd.dcx").entries if e.name == "a32.tae"))
    animations = dump_tae(path)
    times, judges = [], []
    for i in (30000, 30010, 30020, 30030):
        events = animations[i]["events"]
        cancel = "4(" if i == 30030 else "115("
        times.append(min(e["start"] for e in events if e["type"] == 0 and
                         e["params"]["Jump Table ID"].startswith(cancel)))
        hit, = [e for e in events if e["type"] == 1]
        require(hit["start"] < times[-1], i)
        judges.append(int(hit["params"]["Behavior Judge ID"]))
    graph = db.row("CalcCorrectGraph", 0)
    curve = [(graph[f"stageMaxVal{i}"], graph[f"stageMaxGrowVal{i}"]) for i in range(5)]
    require(all(graph[f"adjPt_maxGrowVal{i}"] == 1 for i in range(5)), "nonlinear scaling")
    anchors = [db.row("HeroStatusParam", 10000+i) for i in range(4)]
    def growth(stat, level):
        value = lerp([(r["totalLevel"], r[stat]) for r in anchors], level)
        return lerp(curve, value) / 10000
    rates, report = [], []
    for tier, wid in enumerate(DONORS):
        w = db.row("EquipParamWeapon", wid)
        require(game.row("EquipParamWeapon", wid) and w["rarity"] == tier and w["wepmotionCategory"] == 32
                and w["correctType_Physics"] == 0 and w["attackElementCorrectId"] == 10000, wid)
        require(not any(w["attackBase"+k] for k in ("Fire", "Thunder", "Dark", "Magic")), wid)
        mvs = []
        for judge in judges:
            # Unique variants override only specific judges. Normal R1 uses family 1500.
            b = (db.row("BehaviorParam_PC", 100000000 + w["behaviorVariationId"]*1000 + judge)
                 or db.row("BehaviorParam_PC", 101500000 + judge))
            atk = db.row("AtkParam_Pc", b["refId"])
            require(b["refType"] == 0 and atk["atkPhys"] == 0, wid)
            mvs.append(atk["atkPhysCorrection"])
        levels = []
        for up in range(4-tier):
            r = db.row("ReinforceParamWeapon", w["reinforceTypeId"]+up)
            require(r["maxReinforceLevel"] == up, (wid, up))
            base = w["attackBasePhysics"] * r["physicsAtkRate"]
            levels.append([base * (1 + w["correctStrength"] * r["correctStrengthRate"] * growth("statStrength", lv)
                                   + w["correctAgility"] * r["correctAgilityRate"] * growth("statDexterity", lv))
                           * sum(mvs)/100 / sum(times) for lv in range(1, 16)])
        rates.append(levels)
        report.append(f"{TIERS[tier]} {wid} AR {w['attackBasePhysics']} base, DPS {levels[0][0]:.2f} to {levels[0][-1]:.2f}")
    return rates, report, times, mvs


def chain(j):
    """Steady cycle of neutral Y inputs. Drop the opening approach if the graph loops."""
    def duration(role):
        sp = j["motions"][role]
        aid = sp.get("id") or j["anim_base"] + j["bank_offset"][sp["bank"]] + sp["motion"]
        meta = json.loads((weapon_mhw.CACHE / f"a000_{aid:06d}.json").read_text(encoding="utf8"))
        require(meta["motion"] == sp["motion"], role)
        return meta["duration"] - 0.12  # Tick's blend into the next clip

    if "moves" in j:
        # Tap Y, side blow, recover to idle. No charge hold.
        neutral = j["moves"]["neutral"]
        steps = [(neutral["windup"], neutral["windup_tap_s"]),
                 ("vslash_tap", j["moves"]["graph"]["vslash_tap"]["edges"]["Y"]["at"]),
                 ("side_blow", duration("side_blow"))]
    else:
        g = j["graph"]
        key, seen, steps = g["start"], {}, []
        while key not in seen:
            seen[key] = len(steps)
            node = g["nodes"][key]
            role = node["role"]
            edge = next((e for e in node["edges"] if e["in"] == "Y" and
                         not {"鬼人化", "鬼人強化"}.intersection(e.get("flags", []))), None)
            if key != g["start"]:
                end = duration(role)
                require(not edge or edge["at"] <= end, (role, edge, end))
                steps.append((role, edge["at"] if edge else end))
            key = edge["to"] if edge else node.get("auto", g["start"])
        steps = steps[seen[key]:]
    hits = []
    for role, seconds in steps:
        windows = j["attacks"].get(role, [])
        mv = j["weapon"]["motion_values"].get(role, [])
        if not isinstance(mv, list):
            mv = [mv]
        require(len(windows) == len(mv), (role, windows, mv))
        hits.extend(v for v, (start, _) in zip(mv, windows) if start / 60 < seconds)
    require(hits and sum(hits) > 0, steps)
    return hits, sum(t for _, t in steps), [r for r, _ in steps]


def calibrate(db, game, weapons):
    import weapon_model as model
    rates, basis, times, mvs = native(db, game)
    d = model.native()
    moves = {m["name"]: m for m in (model.melee(p, d) for p in weapon_mhw.datafiles())}
    doc, table = {}, {}
    for wid, (name, tier, _) in weapons.items():
        m = moves[name]
        factors, ratios = [], []
        for up, levels in enumerate(rates[tier]):
            row = []
            for lv, dps in enumerate(levels):
                factor = round(m["target"] * dps / m["neutral"], 7)
                ratios.append(sum(max(1, floor(factor*v+0.5)) for v in m["hits"]) / m["seconds"] / dps / m["target"])
                require(0.9 <= ratios[-1] <= 1.1, (wid, up, lv+1, ratios[-1]))  # whole HP per hit
                require(not up or factor > factors[-1][lv], (wid, up, lv+1))
                require(not row or factor > row[-1], (wid, up, lv+1))
                row.append(factor)
            factors.append(row)
        doc[str(wid)] = factors
        share = model.class_share(model.CLASS_OF[name], d)
        table[name, tier] = (f"| {name} | {TIERS[tier]} | {', '.join(m['roles'])} | {sum(m['hits']):g} / {m['seconds']:.3f} | "
                             f"{m['target']/share:.2f} | {m['target']/share*m['best']/m['neutral']:.2f} |")
    return doc, [
        "Native benchmark uses the base build a32.tae one-hand R1 30000/10/20/30, JT115 links then JT4 recovery "
        f"({', '.join(f'{x:.3f}' for x in times)} s). BehaviorParam_PC family 1500 gives physical corrections {mvs}. "
        "Base AR × ReinforceParamWeapon.physicsAtkRate × (1 + STR and DEX bonuses from CalcCorrectGraph 0), "
        "using Wylder HeroStatusParam 10000–3 interpolated at levels 1–15. Unbuffed raw damage before defenses.",
        *["* "+s for s in basis], "",
        "Neutral Y cycles include automatic links and the runner's 0.12 s end blend. GS includes windup, tap and side blow. "
        "Each class is measured against the native class closest to it (weapon_model.py); the plain chain and the best loop lie "
        "equally far below and above the target. No stamina rests, misses or defense. Table: python tools/streams/weapon_balance.py.",
        "", "| Class | Tier | Cycle | MV / seconds | Plain chain x class | Best loop x class |", "|---|---|---|---:|---:|---:|",
        *[table[k] for k in sorted(table)]]
