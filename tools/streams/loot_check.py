"""What does an expedition give? Draws from built item tables, on the real Limveld layouts. Reads only; about 20 s.

    tools/.venv/Scripts/python.exe tools/streams/loot_check.py [folder with regulation.bin ...] [--runs 4000] [--data data/guns_v2]
    ... loot_check.py --places maps.txt        # once: output of tools/nightwatch/data/loot_probe.cs.txt -> loot_places.json

Exact: tables, weights, layouts, which lots lie at which site. ASSUMED (data/streams/loot.json "expedition"): what a player gets round to;
a site map holds all its variations at once, so each chest / boss counts 1 / number of variations. "Offered" = lies in a chest or is one of
the choices of a boss reward, taken or not. Rolls for the own class are rolled over all classes together. Merchants: one of the 21 stock
sets (flags 90000-90020) per expedition; what lies in it is listed apart and never added to the finds."""
import argparse, bisect, collections, itertools, json, random, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]; sys.path.insert(0, str(ROOT/"tools/streams"))
import loot_imports, regulation as R, runs_great_hollow as hollow  # noqa: E402
from param_codec import schema_for  # noqa: E402
PLACES = Path(__file__).parent/"loot_places.json"
STOCKS = (1, 3, 4, 5)            # ShopLineupParam id // 1000: two common merchants' shelves, the rare and the legendary one


class Tables:
    def __init__(self, folder): self.data, self.version = R.tables(folder); self.kept = {}
    def rows(self, name):
        if name not in self.kept:
            c = schema_for(ROOT, "NR", name, self.version); self.kept[name] = [(r[0], c.decode(r[2])) for r in R.Raw(self.data[name]).rows]
        return self.kept[name]
    def table(self, name): return dict(reversed(self.rows(name)))


def places(path):
    out = collections.defaultdict(lambda: {"chests": collections.Counter(), "npcs": collections.Counter()})
    for line in Path(path).read_text().splitlines():
        kind, name, i, chest, n = line.split(); key = name[1:12] if name.startswith("m60") else name[1:6].replace("_", "")
        if kind == "T": out[key]["chests"][int(i)] += int(n)
        else: out[key]["npcs"][int(i)] += int(n)
    if len(out) < 100: raise SystemExit(f"loot: only {len(out)} maps in {path}: the probe did not run")
    PLACES.write_text(json.dumps({k: {a: {str(i): n for i, n in sorted(c.items())} for a, c in v.items()} for k, v in sorted(out.items())}, separators=(",", ":"))+"\n")
    print(PLACES, len(out), "maps")


class Draw:
    def __init__(self, t, rng):
        self.rng, self.lots = rng, {k: t.table("ItemLotParam_"+k) for k in ("map", "enemy")}; self.items = collections.defaultdict(list)
        for i, r in t.rows("ItemTableParam"):
            if r["chanceWeight"] > 0: self.items[i].append((r["chanceWeight"], r["itemCategory"], r["itemId"]))
        self.sums, self.slots = {}, {}
    def pick(self, key, rows):
        if key not in self.sums: self.sums[key] = list(itertools.accumulate(r[0] for r in rows))
        s = self.sums[key]; return rows[bisect.bisect_right(s, self.rng.random()*s[-1])]
    def lot(self, kind, i):
        if (kind, i) not in self.slots:
            r = self.lots[kind].get(i); self.slots[kind, i] = r and [(r[f"lotItemBasePoint0{j}"], r[f"lotItemCategory0{j}"], r[f"lotItemId0{j}"]) for j in range(1, 9) if r[f"lotItemBasePoint0{j}"] > 0]
        rows = self.slots[kind, i]
        if not rows: return None
        _, cat, item = self.pick((kind, i), rows)
        for _ in range(12):
            if cat != 7: return cat, item
            if not self.items[item]: return None
            _, cat, item = self.pick(item, self.items[item])
        raise SystemExit(f"loot: table loop at {item}")
    def chain(self, kind, i, most):
        out = []
        for k in range(i, i+most):
            if k not in self.lots[kind]: break
            out.append(self.lot(kind, k))
        return out


def shops(t, custom, guns, strikes, retired):
    """what the merchants' stock sets hold (loot_weapons.py: four stocks of 1000 ids; 21 sets, one drawn per expedition)"""
    sets = collections.defaultdict(lambda: [[], []]); price = collections.defaultdict(set)
    for i, r in t.table("ShopLineupParam").items():
        if i//1000 not in STOCKS or not 90000 <= r["eventFlag_forRelease"] <= 90020: continue
        kind = 0 if r["equipType"] == 6 and custom.get(r["equipId"]) in guns else 1 if r["equipType"] == 3 and r["equipId"] in strikes else None
        if kind is None: continue
        key = guns[custom[r["equipId"]]] if kind == 0 else strikes[r["equipId"]]; sets[i//1000, r["eventFlag_forRelease"]][kind].append(key); price[key].add(r["value"])
        if kind and (r["equipId"] in retired or r["sellQuantity"] != 1): print("   SHOP: wrong strike row", i)
    for k in STOCKS:
        here = [sets[k, f] for f in range(90000, 90021)]; g, s = (sum(bool(x[n]) for x in here)/21 for n in (0, 1))
        print(f"   merchant stock {k*1000}: a strike in {s:.0%} of runs ({', '.join(sorted({x for h in here for x in h[1]})) or 'none'}); a gun in {g:.0%} ({', '.join(sorted({x for h in here for x in h[0]})) or 'none'})")
    print("   prices: "+", ".join(f"{k} {'/'.join(map(str, sorted(v)))}" for k, v in sorted(price.items())))


def simulate(folder, runs, cfg, seed=1, stock=True):
    t, rng = Tables(folder), random.Random(seed); d = Draw(t, rng); P = json.loads(PLACES.read_text()); npc = t.table("NpcParam")
    weapon = {i: r["rarity"] for i, r in t.rows("EquipParamWeapon")}; custom = {i: r["targetWeaponId"] for i, r in t.rows("EquipParamCustomWeapon")}
    ours, _ = loot_imports.sets(lambda i: i in custom); owner = {i: k for k, v in ours.items() for i in v}
    ids = json.loads((loot_imports.DATA/"nightwatch_ids.json").read_text(encoding="utf-8")); goods = set(ids["goods"].values()); label = {i: k for k, i in ids["goods"].items()}
    retired = {ids["goods"][k] for k in ids.get("retired_goods", [])}; gun_name = {w["weapon"]: k for k, w in ids["weapons"].items()}
    gh = hollow.patterns(t); layouts, variations = collections.defaultdict(list), collections.defaultdict(set)
    for r in t.table("LotResultSmallBaseAndSpot").values():
        if r["patternId"] not in gh: layouts[r["patternId"]].append(r["smallBaseMapId"]); variations[r["smallBaseMapId"]].add(r["variationId"])
    world = [int(i) for k, v in P.items() if k.startswith("60_4") and not k.endswith("_40") for i, n in v["chests"].items() for _ in range(n)]
    seen = {}
    for s in variations:
        p = P.get(f"{s:04d}", {"chests": {}, "npcs": {}}); n = len(variations[s])
        orbs = [(max(r["rewardItemLot_1"], r["rewardItemLot_2"]), k) for i, k in p["npcs"].items() if (r := npc.get(int(i))) and max(r["rewardItemLot_1"], r["rewardItemLot_2"]) > 0]
        seen[s] = [(int(i), k, n) for i, k in p["chests"].items()], [(i, k, n) for i, k in orbs]
    camp = lambda s: s//100 in (30, 32, 34, 38) and (seen[s][0] or seen[s][1]); field = lambda s: s//100 == 46 and s >= 4650 and seen[s][1]
    tot, some, by_set, by_tier, tier_all, weapons, days = collections.Counter(), collections.Counter(), collections.Counter(), collections.Counter(), collections.Counter(), collections.Counter(), {"day1": [], "day2": []}
    plans = list(layouts.values()); counts = []; which = collections.Counter()
    for _ in range(runs):
        sites = rng.choice(plans); camps, fields = [s for s in sites if camp(s)], [s for s in sites if field(s)]; rng.shuffle(camps); rng.shuffle(fields); total = 0; kinds = set(); strikes = 0; gun_tier = set()
        for day in ("day1", "day2"):
            plan, got = cfg["expedition"][day], []
            visit = [camps.pop() for _ in range(min(len(camps), plan["camps"]))]; fight = [fields.pop() for _ in range(min(len(fields), plan["field_bosses"]))]
            for s in visit:
                for i, k, n in seen[s][0]:
                    for _ in range(k):
                        if rng.random() < cfg["expedition"]["chests_opened"]/n: tot["chests"] += 1; got += d.chain("map", i, 3)
                for i, k, n in seen[s][1]:
                    for _ in range(k):
                        if rng.random() < 1/n: tot["boss rewards"] += 1; got += d.chain("enemy", i, 3)
            for s in fight: i, k, n = rng.choice(seen[s][1]); tot["boss rewards"] += 1; got += d.chain("enemy", i, 3)
            for i in rng.sample(world, plan["world_chests"]): tot["chests"] += 1; got += d.chain("map", i, 3)
            mine = 0
            for x in got:
                if not x: continue
                cat, item = x
                if cat == 1 and item in goods: strikes += 1; which[item] += 1; tot[day+" call-ins"] += 1
                if cat not in (2, 6): continue
                wid = custom.get(item, item) if cat == 6 else item; tier = weapon.get(wid, -1); tot["weapons"] += 1; tot[day+" weapons"] += 1; tier_all[tier] += 1
                if wid in owner: mine += 1; by_set[owner[wid]] += 1; by_tier[tier] += 1; weapons[wid] += 1; kinds.add(owner[wid])
                if owner.get(wid) == "nightwatch": tot["guns"] += 1; tot[f"guns {tier}"] += 1; gun_tier.add(tier)
            days[day].append(mine); total += mine
        counts.append(total); some["strike"] += strikes > 0; some["three strikes"] += strikes > 2
        for k in gun_tier: some[f"gun {k}"] += 1
        for k in kinds: some[k] += 1
    n = runs; mean = sum(counts)/n; q = sorted(counts)
    print(f"== {folder}\n   {n} expeditions, per expedition: {tot['chests']/n:.1f} chests, {tot['boss rewards']/n:.1f} boss rewards, {tot['weapons']/n:.1f} weapons offered ({tot['day1 weapons']/n:.1f} on day 1)")
    print(f"   OURS offered: {mean:.2f} ({mean*n/max(1, tot['weapons']):.1%} of all); half the runs {q[n//4]}-{q[3*n//4]}; none at all {counts.count(0)/n:.0%}; at least one on day 1: {sum(x > 0 for x in days['day1'])/n:.0%}")
    print("   per set: "+", ".join(f"{k} {by_set[k]/n:.2f} (seen in {some[k]/n:.0%} of runs, {len(v)} weapons)" for k, v in ours.items()))
    print("   by rarity, ours of all: "+", ".join(f"{('common', 'uncommon', 'rare', 'legendary')[k]} {by_tier[k]/n:.2f} of {tier_all[k]/n:.2f}" for k in range(4)))
    print(f"   GUNS: {tot['guns']/n:.2f} per expedition, at least one in {some['nightwatch']/n:.0%} of runs (epic {some['gun 2']/n:.0%}, legendary {some['gun 3']/n:.0%})"+(f"; BELOW EPIC {(tot['guns 0']+tot['guns 1'])/n:.2f}" if tot["guns 0"]+tot["guns 1"] else ""))
    print("      "+", ".join(f"{gun_name.get(i, i)} {weapons[i]/n:.3f}" for i in ours["nightwatch"]))
    print(f"   STRIKES found: {sum(which.values())/n:.2f} per expedition ({tot['day1 call-ins']/n:.2f} on day 1, {tot['day2 call-ins']/n:.2f} on day 2), at least one in {some['strike']/n:.0%} of runs, three or more in {some['three strikes']/n:.0%}")
    print("      "+(", ".join(f"{label[i]} {c/n:.3f}" for i, c in sorted(which.items())) or "none")+("; RETIRED ONES STILL DROP" if retired & set(which) else ""))
    if stock: shops(t, custom, gun_name, label, retired)
    never = [i for v in ours.values() for i in v if not weapons[i]]; print("   never drawn:", never or "none")
    return mean


if __name__ == "__main__":
    p = argparse.ArgumentParser(); p.add_argument("folders", nargs="*", default=[str(ROOT/"extracted/streams/lead")]); p.add_argument("--runs", type=int, default=4000); p.add_argument("--places"); p.add_argument("--data", help="folder with the ids, guns and loot.json that belong to the build, e.g. data/guns_v2"); a = p.parse_args()
    if a.places: places(a.places)
    else:
        if a.data: loot_imports.use(ROOT/a.data)
        cfg = json.loads(loot_imports.CFG.read_text(encoding="utf8")); slow = {**cfg, "expedition": cfg["expedition"]["slow_player"]}
        for f in a.folders: simulate(Path(f), a.runs, cfg); print("   --- the same with a slow player:"); simulate(Path(f), a.runs//2, slow, stock=False)
