"""Damage per second of Nightreign's own weapons: neutral one-hand R1 chain, unbuffed, on one body -> extracted/nightwatch/native/native_dps.json.

    tools/.venv/Scripts/python.exe tools/nightwatch/data/native_dps.py

Same method as tools/daybreak/loot_damage.py native() (which measures the greataxe only), for every melee class: motion values of the hits of
30000 + n*10, time until the next attack is allowed, base attack of all elements with the growth of hero 10000's strength and dexterity, enemy
defence ignored. {rarity: {class: [weapons, HP/s at level 1..15 without upgrades]}}, class = median over its weapons; "all" = mean of the classes."""
import collections, json, statistics, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[3]; sys.path[:0] = [str(ROOT/"tools/daybreak"), str(ROOT/"tools/weapons")]
import regulation as R  # noqa: E402
from loot_damage import lerp  # noqa: E402
from param_codec import schema_for  # noqa: E402
from weapons_common import DB, binder  # noqa: E402
from weapons_player import dump_tae  # noqa: E402
CLASSES = {20: "dagger", 22: "claws", 23: "straight sword", 24: "twinblade", 25: "greatsword", 26: "colossal sword", 27: "thrusting sword", 28: "curved sword", 29: "katana", 30: "axe", 31: "colossal weapon", 32: "greataxe", 33: "hammer",
           34: "flail", 35: "great hammer", 36: "spear", 37: "great spear", 38: "halberd", 39: "heavy thrusting sword", 40: "curved greatsword", 50: "reaper"}   # by the names of their weapons
OUT = ROOT/"extracted/nightwatch/native"


def main():
    data, version = R.tables(DB); raw = {}
    def row(name, i):
        if name not in raw: raw[name] = (R.Raw(data[name]).by_id, schema_for(ROOT, "NR", name, version))
        r = raw[name][0].get(i); return r and raw[name][1].decode(r[2])
    graph = row("CalcCorrectGraph", 0); curve = [(graph[f"stageMaxVal{i}"], graph[f"stageMaxGrowVal{i}"]) for i in range(5)]; anchors = [row("HeroStatusParam", 10000+i) for i in range(4)]
    growth = lambda stat, lv: lerp(curve, lerp([(r["totalLevel"], r[stat]) for r in anchors], lv))/10000
    row("EquipParamWeapon", 0); weapons = {i: row("EquipParamWeapon", i) for i in raw["EquipParamWeapon"][0] if 1000000 <= i < 40000000}
    work = OUT/"tae"; work.mkdir(parents=True, exist_ok=True); entries = {e.name: e.data for e in binder(DB/"chr/c0000.anibnd.dcx").entries}
    used = collections.Counter(w["wepmotionCategory"] for w in weapons.values()); print(dict(used))
    out = collections.defaultdict(dict)
    for cat in used:
        f = work/f"a{cat}.tae"
        if f"a{cat}.tae" not in entries: continue
        f.write_bytes(entries[f"a{cat}.tae"]); anims = dump_tae(f); steps = []
        for i in range(30000, 30060, 10):
            E = anims.get(i, {}).get("events") or []; hits = [e for e in E if e["type"] == 1]
            if not hits: break
            can = [e["start"] for e in E if e["type"] == 0 and e["params"]["Jump Table ID"].startswith("115(") and e["start"] > hits[0]["start"]]
            free = [e["start"] for e in E if e["type"] == 0 and e["params"]["Jump Table ID"].startswith("4(") and e["start"] > hits[0]["start"]]
            if not (can or free): break
            steps.append((sorted({int(e["params"]["Behavior Judge ID"]) for e in hits}), min(can or free), min(free or can)))
        if len(steps) < 2: print("no chain read for class", cat); continue
        time = sum(s[1] for s in steps[:-1])+steps[-1][2]
        for rarity in range(4):
            rates = []
            for i, w in weapons.items():
                if w["wepmotionCategory"] != cat or w["rarity"] != rarity or i % 10000 or not w["attackBasePhysics"]: continue
                mv = 0
                for judges, *_ in steps:
                    for j in judges:
                        b = row("BehaviorParam_PC", 100000000+w["behaviorVariationId"]*1000+j) or row("BehaviorParam_PC", 100000000+w["behaviorVariationId"]//100*100000+j) \
                            or row("BehaviorParam_PC", 100000000+w["wepType"]*0+w["behaviorVariationId"]//100*100*1000+j)
                        a = b and b["refType"] == 0 and row("AtkParam_Pc", b["refId"]); mv += a["atkPhysCorrection"] if a else 0
                if not mv: continue
                r = row("ReinforceParamWeapon", w["reinforceTypeId"]); base = w["attackBasePhysics"]*r["physicsAtkRate"]+sum(w["attackBase"+k] for k in ("Fire", "Thunder", "Dark", "Magic"))
                rates.append([base*(1+w["correctStrength"]*r["correctStrengthRate"]*growth("statStrength", lv)+w["correctAgility"]*r["correctAgilityRate"]*growth("statDexterity", lv))*mv/100/time for lv in range(1, 16)])
            if rates: out[rarity][cat] = [len(rates), [round(statistics.median(x[k] for x in rates), 2) for k in range(15)]]
        print(cat, CLASSES.get(cat, "?"), "chain", len(steps), f"{time:.2f} s", {t: (out[t][cat][0], out[t][cat][1][0], out[t][cat][1][-1]) for t in range(4) if cat in out[t]})
    for t in out: out[t]["all"] = [sum(v[0] for v in out[t].values()), [round(statistics.mean(v[1][k] for v in out[t].values()), 2) for k in range(15)]]
    for t in sorted(out): print(t, out[t]["all"])
    (OUT/"native_dps.json").write_text(json.dumps({"comment": "Written by tools/nightwatch/data/native_dps.py", **out}, indent=0)+"\n", encoding="utf-8")


if __name__ == "__main__": main()
