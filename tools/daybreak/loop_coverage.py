"""Can everything we registered appear in an endless run, in which loop, and how often? Fails (exit 1) when something can not.

    tools/.venv/Scripts/python.exe tools/daybreak/loop_coverage.py [--lead folder] [--loop folder] [--enc folder] [--all]     --all: every line

Run after loop_tables.py. EXACT from the tables: layouts, sites, item tables and the curves (the same rules as src/poopreign/loop_tables.cpp;
trades refused by a conflict are not counted, under 1 %). MODELLED: a loop lasts 45 minutes (28 by day), one player gets round to VISITS places
and to the chests of data/daybreak/loot.json "expedition". SIMULATED: invasions, with the rules of raid_director.cpp but no limit on how many run at
once and always safe ground: an upper bound.
"On the map" = stands somewhere on that loop's map; "met" = the modelled player gets there. Item chance = 1 - exp(-expected number)."""
import argparse, collections, json, math, random, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]; sys.path[:0] = [str(ROOT/"tools/daybreak"), str(ROOT/"tools/poopreign")]
import loot_check, loot_imports, lotf_overlay, runs_great_hollow as hollow, runs_themes as themes  # noqa: E402
LOOPS, MINUTES, DAY = range(1, 7), 45, ((0, 14), (18, 32))
VISITS = dict(camp=4, field=4, world=4)   # as in runs_coverage.py
HELPERS = {"minecraft.impact": "invisible host of a hit effect, not an enemy", "minecraft.impact_ror2": "invisible host of a hit effect, not an enemy"}
read = lambda p: json.loads(Path(p).read_text(encoding="utf-8-sig"))
at = lambda curve, loop: curve[min(loop, len(curve))-1]


def line(points, x):
    if x <= points[0][0]: return points[0][1]
    for (a, u), (b, v) in zip(points, points[1:]):
        if x <= b: return u+(v-u)*(x-a)/(b-a)
    return points[-1][1]


def coefficient(minutes, loop): return (1+.045*minutes)*1.15**(loop-1)


def nights(j, loop):
    """{map: chance per run}, both nights"""
    n = len(j["layouts"]); u = at(j["upgrade"], loop); out = {}
    for k in (0, 1):
        count = collections.Counter(r[1+k] for r in j["layouts"]); rare = set(j["rare"][k]); have = sum(count[m] for m in rare)/n
        for m, c in count.items(): out[m] = c/n+u*(1-have)/len(rare) if m in rare else c/n*(1-u)
        for m, c in collections.Counter(r[3+k] for r in j["layouts"] if r[3+k]).items(): out[m] = out.get(m, 0)+c/n
    return out


def sites(j, loop, patterns):
    """{(site, variation): expected lots per run}"""
    u, out = at(j["upgrade"], loop), {}
    for s in j["list"]:
        count = collections.Counter(v for _, _, v in s["lots"]); have = collections.defaultdict(set); rows = collections.Counter(p for _, p, v in s["lots"] if v not in s["rare"])
        for _, p, v in s["lots"]: have[p].add(v)
        for v, c in count.items():
            if v in s["rare"]: out[s["site"], v] = (c+sum(1-(1-u/len(s["rare"]))**k for p, k in rows.items() if v not in have[p]))/patterns
            else:
                lost = u if s["rare"] else 0; out[s["site"], v] = c*(1-lost)/patterns
    return out


class Loot:
    def __init__(self, t, cfg):
        self.t, self.lots = t, {k: t.table("ItemLotParam_"+k) for k in ("map", "enemy")}; self.items = collections.defaultdict(list); self.memo = {}
        for i, r in t.rows("ItemTableParam"):
            if r["chanceWeight"] > 0: self.items[i].append((r["chanceWeight"], r["itemCategory"], r["itemId"]))
        self.visits = collections.Counter(); self.chests = 0; P = read(loot_check.PLACES); npc = t.table("NpcParam"); gh = hollow.patterns(t); plan = cfg["expedition"]
        layouts, variations = collections.defaultdict(list), collections.defaultdict(set)
        for r in t.table("LotResultSmallBaseAndSpot").values():
            if r["patternId"] not in gh: layouts[r["patternId"]].append(r["smallBaseMapId"]); variations[r["smallBaseMapId"]].add(r["variationId"])
        seen = {}
        for s, v in variations.items():
            p = P.get(f"{s:04d}", {"chests": {}, "npcs": {}}); orbs = [(max(r["rewardItemLot_1"], r["rewardItemLot_2"]), k) for i, k in p["npcs"].items() if (r := npc.get(int(i))) and max(r["rewardItemLot_1"], r["rewardItemLot_2"]) > 0]
            seen[s] = [(int(i), k/len(v)) for i, k in p["chests"].items()], [(i, k/len(v)) for i, k in orbs]
        days = [plan["day1"], plan["day2"]]; want = {k: sum(d[k] for d in days) for k in ("camps", "field_bosses", "world_chests")}
        for here in layouts.values():
            camps = [s for s in here if s//100 in (30, 32, 34, 38) and any(seen[s])]; fields = [s for s in here if s//100 == 46 and s >= 4650 and seen[s][1]]
            for s in camps:
                w = min(1, want["camps"]/len(camps))/len(layouts)
                for i, k in seen[s][0]: self.visits["map", i] += w*k*plan["chests_opened"]; self.chests += w*k*plan["chests_opened"]
                for i, k in seen[s][1]: self.visits["enemy", i] += w*k
            for s in fields:
                w = min(1, want["field_bosses"]/len(fields))/len(layouts)
                for i, _ in seen[s][1]: self.visits["enemy", i] += w/len(seen[s][1])
        world = [int(i) for k, v in P.items() if k.startswith("60_4") and not k.endswith("_40") for i, n in v["chests"].items() for _ in range(n)]; self.chests += want["world_chests"]
        for i in world: self.visits["map", i] += want["world_chests"]/len(world)
    def spread(self, category, i, depth=0):
        if category != 7: return {(category, i): 1.}
        if i not in self.memo:
            if depth > 12: raise SystemExit(f"loot: table loop at {i}")
            out = collections.Counter(); total = sum(r[0] for r in self.items[i])
            for w, c, x in self.items[i]:
                for k, p in self.spread(c, x, depth+1).items(): out[k] += p*w/total
            self.memo[i] = dict(out)
        return self.memo[i]
    def expected(self, j, loop):
        change = {("map" if n.endswith("map") else "enemy", i, slot): own*at(j["factor"][("rare", "legendary", "strike")[k]], loop) for n, rows in j["weights"].items() for i, slot, own, k in rows}; out = collections.Counter()
        for (kind, first), v in self.visits.items():
            for i in range(first, first+3):
                r = self.lots[kind].get(i)
                if r is None: break
                slots = [(max(r[f"lotItemBasePoint0{s}"], round(change.get((kind, i, s), 0))), r[f"lotItemCategory0{s}"], r[f"lotItemId0{s}"]) for s in range(1, 9) if r[f"lotItemBasePoint0{s}"] > 0]; total = sum(s[0] for s in slots)
                for w, c, x in slots:
                    for k, p in self.spread(c, x).items(): out[k] += v*p*w/total
        return out


def invasions(cfg, runs=300):
    """(mean invasions per loop, {unit: [chance to be sent at least once in loop L]})"""
    rng = random.Random(5); P = cfg["pressure"]; pool = [v for v in cfg["invasions"] if v["enabled"]]; number = collections.Counter(); met = collections.defaultdict(collections.Counter)
    def pick(w):
        r = rng.random()*sum(w)
        for i, x in enumerate(w):
            r -= x
            if x > 0 and r < 0: return i
        return -1
    for _ in range(runs):
        for loop in LOOPS:
            seen = set(); wait = P["first_check_s"] if loop == 1 else 0; miss = 0
            for minute in range(MINUTES*4):
                m = minute/4
                if not any(a <= m < b for a, b in DAY): continue
                wait -= 15
                if wait > 0: continue
                k = coefficient((loop-1)*MINUTES+m, loop); wait = line(P["interval_s"], k)*(.85+.3*rng.random())
                if rng.random() >= min(1, line(P["chance"], k)+miss*P["miss_bonus"]): miss += 1; continue
                miss = 0; wait = max(wait, line(P["cooldown_s"], k)); number[loop] += 1; v = pool[pick([line(x["weight"], k) for x in pool])]
                left = min(round(line(v["bodies"], k)), int(line(P["body_budget"], k))); credits = line(v["credits"], k)*(.9+.2*rng.random()); have = collections.Counter()
                for _ in range(max(1, round(line(v["arrival"].get("count", [[1, 0]]), k)))):
                    ships = v["arrival"].get("transports", [])
                    if ships: seen.add(ships[pick([line(x["weight"], k) for x in ships])]["id"]); left -= 1
                while left > 0:
                    w = [line(u["weight"], k) if u.get("from", 0) <= k and u["cost"] <= credits and have[u["id"]] < max(1, int(line(u.get("max", [[1, 99]]), k)+1e-6)) else 0 for u in v["units"]]
                    worth = min(max((u["cost"] for u, x in zip(v["units"], w) if x), default=0), credits/left*.45); i = pick([0 if u["cost"] < worth else x for u, x in zip(v["units"], w)])
                    if i < 0: break
                    u = v["units"][i]; credits -= u["cost"]; have[u["id"]] += 1; left -= 1
                seen |= set(have)
            for i in seen: met[i][loop] += 1
    return [number[l]/runs for l in LOOPS], {i: [c[l]/runs for l in LOOPS] for i, c in met.items()}


def passive(c, quality):
    """chance of each quality step of src/poopreign/items.cpp Loot(): common, uncommon, legendary, boss"""
    late = math.log2(max(1, c)); late = late/(late+3); q = max(0, min(1, quality))
    if quality < 0: two, one = .015+.075*late, .17+.28*late; return [1-one, one-two, two, 0]
    three, two, one = .36*q*q+.18*late, .12+.57*q+.22*late, min(1, .60+.40*q+.12*late); return [1-one, one-max(two, three), max(0, two-three), three]


def main(a):
    t = loot_check.Tables(a.lead) if a.tables is None else a.tables; j = read(a.loop/"root/data/poopreign/loop_tables.json"); manifest = read(a.enc/"root/data/poopreign/native_manifest.json")["encounters"]; bad = []; f = lambda v: " ".join(f"{x:6.1%}" for x in v)
    content = read(ROOT/"data/daybreak/content.json"); kept = {r["id"]: r for r in (*content["keep"], *lotf_overlay.kept())}; defs = {e["id"]: e for e in read(ROOT/"data/enemies.json")["entries"]}
    import universal_pools; alias = {i: d["equivalent_to"] for i, d in universal_pools.definitions().items() if d.get("equivalent_to")}; patterns = len(j["nights"]["layouts"]); cfg = read(loot_imports.CFG)
    N = [nights(j["nights"], l) for l in LOOPS]; V = [sites(j["sites"], l, patterns) for l in LOOPS]
    # --- enemies and bosses: miss = chance that no place of a kind holds it
    miss = collections.defaultdict(lambda: [1.]*6); ways = collections.defaultdict(set); roles = collections.defaultdict(set); fights = {}
    poi = sum(r["smallBaseMapId"]//100 in (30, 32, 34, 38) for r in t.table("LotResultSmallBaseAndSpot").values() if r["patternId"] not in hollow.patterns(t))/patterns
    for e in manifest:
        m = int(e["map"][1:3])*100+int(e["map"][4:6]) if not e["map"].startswith("m60") else 0; role = e["run_role"]; who = {x["registry"] for x in e["members"]}
        if role.startswith("night") or role == "wave": p, label = [n.get(m, 0) for n in N], f"night {e['day']}" if role != "wave" else f"wave {e['day']}"
        elif role in ("camp", "camp_chief", "field"): v = e["members"][0]["variation"]; p, label = [s.get((m, v), 0) for s in V], "camp" if role != "field" else "field"
        else: p, label = [.5 if e["map"].endswith("_00") else 0.]*6, "open world"
        key = (label, e["map"], e["members"][0]["variation"], e["slot"].split("/")[1])
        for i in who:
            ways[i].add(label.split()[0] if label.startswith("wave") else label); roles[i].add((key, tuple(p)))
        if role.startswith("night") or role in ("field", "camp_chief"): fights[label, m, e["members"][0]["variation"], e["name"]] = p
    for i, places in roles.items():
        for _, p in places: miss[i] = [x*(1-min(1, q)) for x, q in zip(miss[i], p)]
    raids = read(ROOT/"data/poopreign/invasions_run.json"); per_loop, sent = invasions(raids); known = {u["id"] for v in raids["invasions"] if v["enabled"] for u in v["units"]} | {x["id"] for v in raids["invasions"] if v["enabled"] for x in v["arrival"].get("transports", [])}
    for i in known: ways[i].add("invasion"); miss[i] = [x*(1-q) for x, q in zip(miss[i], sent.get(i, [0]*6))]
    placed, todo, support = set(ways), list(ways), {}
    controllers = read(a.enc/"work/controller_eligibility.json") if (a.enc/"work/controller_eligibility.json").exists() else {}
    lotf = a.enc/"work/controller_eligibility_lotf.json"; controllers.update(read(lotf) if lotf.exists() else {})
    while todo:
        i = todo.pop(); d, k = defs.get(i, {}), controllers.get(i, {})
        for child in (d.get("successor", {}).get("id"), *[x["id"] for x in d.get("companions", [])], *(k.get("dependencies") or []), *(k.get("reinforcements") or [])):
            if child and child not in placed and child not in support: support[child] = i; todo.append(child)
    lines, never = [], []
    for i in sorted(kept):
        if i in placed:
            p = [1-x for x in miss[i]]; lines.append((i, ", ".join(sorted(ways[i])), p))
            if max(p) <= 0: bad.append(f"{i}: placed, but never drawn")
        elif i in support: lines.append((i, f"comes with {support[i]}", [1-x for x in miss[support[i]]] if support[i] in placed else None))
        elif i in alias: never.append((i, f"second name of {alias[i]}"))
        elif i in HELPERS: never.append((i, HELPERS[i]))
        else: bad.append(f"{i}: no way to appear ({defs.get(i, {}).get('status', 'not in the registry')})")
    print(f"ENEMIES AND BOSSES: {len(kept)} kept, {sum(i in placed for i in kept)} placed, {sum(i in support and i not in placed for i in kept)} come with a fight, {len(never)} are no enemies of their own; {len(content['drop'])} dropped on purpose")
    for i, why in never: print(f"   never: {i}: {why}")
    first = {i: next((l for l, x in zip(LOOPS, p) if x > 0), None) for i, _, p in lines if p}; late = {i: l for i, l in first.items() if l != 1}
    print("   possible from loop 1:", sum(l == 1 for l in first.values()), " later:", ", ".join(f"{i} ({l})" for i, l in sorted(late.items(), key=lambda x: (x[1] or 99, x[0]))) or "none")
    print("   lowest chance on the map in loop 1:", ", ".join(f"{i} {p[0]:.1%}" for i, _, p in sorted((x for x in lines if x[2] and x[2][0] > 0), key=lambda x: x[2][0])[:12]))
    if a.all: [print(f"   {i:42} {w:44} {f(p) if p else ''}") for i, w, p in lines]
    low = [(m, x) for n in N for m, x in n.items() if x <= 0]; pools = [{r[k] for r in j["nights"]["layouts"]} for k in (1, 2)]
    if low or pools[0] & pools[1]: bad.append(f"night bosses: {low} {pools[0] & pools[1]}")
    lords = read(a.loop/"root/data/poopreign/roguelike.json")["loop"]["nightlords"]; top = max(n["tier"] for n in lords); chance = {n["name"]: [] for n in lords}
    for l in LOOPS:
        c = [n["name"] for n in lords if n["tier"] == l or l > top and n["tier"] >= top-1]
        for n in chance: chance[n].append((n in c)/len(c))
    print(f"NIGHT BOSSES: night 1 {len(pools[0])}, night 2 {len(pools[1])}, none on both; all possible in every loop\nNIGHTLORDS (loop 1..6, the draw never repeats the previous one):"); [print(f"   {n:42} {f(p)}") for n, p in chance.items()]
    bad += [f"Nightlord {n} never drawn" for n, p in chance.items() if max(p) == 0]
    # --- items
    loot = Loot(t, cfg); E = [loot.expected(j["loot"], l) for l in LOOPS]; rarity = {i: r["rarity"] for i, r in t.rows("EquipParamWeapon")}; custom = {i: r["targetWeaponId"] for i, r in t.rows("EquipParamCustomWeapon")}
    ours, missing = loot_imports.sets(lambda i: i in custom); ids = read(loot_imports.DATA/"nightwatch_ids.json"); retired = {ids["goods"][k] for k in ids.get("retired_goods", [])}
    if missing: bad.append(f"weapons without a row: {missing}")
    names = {i: k for k, i in ids["goods"].items()}; weapon = {}; goods = {}
    for l, e in zip(LOOPS, E):
        for (c, i), x in e.items():
            if c == 6: weapon.setdefault(custom.get(i, i), [0]*6)[l-1] += x
            elif c == 1 and i in names: goods.setdefault(i, [0]*6)[l-1] += x
    chance = lambda v: [1-math.exp(-x) for x in v]
    for i in sorted({i for v in ours.values() for i in v}):
        if min(weapon.get(i, [0])) <= 0: bad.append(f"weapon {i} never drops")
        elif a.all: print(f"   weapon {i} rarity {rarity[i]:42} {f(chance(weapon[i]))}")
    for i, k in names.items():
        if i in retired:
            if i in goods: bad.append(f"retired strike {k} still drops")
        elif min(goods.get(i, [0])) <= 0: bad.append(f"strike {k} never drops")
    sold = collections.defaultdict(set)   # strike -> loops in which a merchant can have it
    for i, r in t.table("ShopLineupParam").items():
        if 20000 <= i < 50000 and r["equipType"] == 3 and r["equipId"] in names: sold[r["equipId"]].add(1)
    rare = min((sum(weapon.get(i, [0])[:1]), i) for v in ours.values() for i in v)
    print(f"ITEMS: {sum(map(len, ours.values()))} weapons {({k: len(v) for k, v in ours.items()})}, all in every loop; rarest {rare[1]}: {chance([rare[0]])[0]:.1%} in loop 1. {len(names)-len(retired)} strikes, all found in every loop, {len(sold)} of them also sold; {len(retired)} retired on purpose.\n   Talismans: no imported ones exist (EquipParamAccessory has Daybreak's rows only).")
    P = read(ROOT/"extracted/daybreak/items/root/data/poopreign/items.json"); off = [x["id"] for x in P["items"] if x["effect"] == "companion" and not P.get("companion_enabled")]; steps = collections.Counter(x["rarity"] for x in P["items"] if x["id"] not in off)
    print(f"   {len(P['items'])} passive items, {dict(steps)} can be drawn in every loop; switched off (companion_enabled false): {', '.join(off) or 'none'}")
    # --- the table
    R = [set(x) for x in j["nights"]["rare"]]; sr = {(s["site"], v) for s in j["sites"]["list"] for v in s["rare"]}; kind = lambda s: "camp" if s//100 in (30, 32, 34, 38) else "field"; mid = [coefficient((l-.5)*MINUTES, l) for l in LOOPS]
    total = lambda tier, own=None: [sum(v[l] for i, v in weapon.items() if rarity.get(i) == tier and (own is None or i in own)) for l in range(6)]; guns = set(ours["nightwatch"]); strikes = [sum(v[l] for v in goods.values()) for l in range(6)]
    extra = [len({(s[2]//5000, s[2]) for s in j["shops"] if s[0] <= l and s[3] == "equipId"}) for l in LOOPS]
    row = lambda n, v, p="{:.2f}": print(f"   {n:58}"+" ".join(f"{p.format(x):>7}" for x in v))
    print("LOOP" + " "*57 + " ".join(f"{l:>7}" for l in LOOPS)); both = [(sum(n[m] for m in R[0] if m in n), sum(n[m] for m in R[1] if m in n)) for n in N]
    row("rare night 1 boss, chance", [x[0] for x in both], "{:.0%}"); row("rare night 2 boss, chance", [x[1] for x in both], "{:.0%}")
    row("one certain rare night boss, chance", [sum(x)/len(R[0] | R[1]) for x in both], "{:.1%}"); row("one certain ordinary night boss, chance", [(2-sum(x))/(sum(map(len, pools))-len(R[0] | R[1])) for x in both], "{:.1%}")
    for k in ("camp", "field"): row(f"rare imported {'camps' if k == 'camp' else 'field bosses'} on the map", [sum(x for (s, v), x in q.items() if (s, v) in sr and kind(s) == k) for q in V])
    row("invasions sent (simulated, upper bound)", per_loop, "{:.1f}"); row("epic weapons offered", total(2)); row("legendary weapons offered", total(3)); row("guns offered", [sum(weapon[i][l] for i in guns) for l in range(6)]); row("legendary guns offered", total(3, guns))
    row("strikes found", strikes); row("at least one strike found, chance", chance(strikes), "{:.0%}"); row("a merchant's stock has a strike, chance", [(8+x/6)/23 for x in extra], "{:.0%}")
    row("passive item from a chest is legendary, chance", [passive(c, -1)[2] for c in mid], "{:.1%}"); row("passive item from a night boss is a boss item, chance", [passive(c, 1)[3] for c in mid], "{:.0%}"); row("coefficient in the middle of the loop", mid, "{:.1f}")
    print("FAILED:\n   "+"\n   ".join(bad) if bad else "OK: everything can appear"); return bool(bad)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter); base = ROOT/"extracted/daybreak"
    p.add_argument("--lead", type=Path, default=base/"lead"); p.add_argument("--loop", type=Path, default=base/"loop"); p.add_argument("--enc", type=Path, default=base/"encounters"); p.add_argument("--all", action="store_true"); a = p.parse_args(); a.tables = None
    sys.exit(main(a))
