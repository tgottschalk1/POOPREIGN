"""Last step of regulation.py: where all imported weapons and call-ins turn up. Numbers: data/streams/loot.json.

Until 2026-12-26 our weapons were entries of the 34 most general pools only; most chests and bosses roll the elemental, status and
"untyped" tables, so an imported weapon was 1-5 % of a roll. Now every general weapon table that picks a weapon TYPE (a "selector")
has one entry of ours -> one table per rarity -> the weapons. Every path goes through exactly one selector, so the share is exact.
Works on the merged tables: rarity comes from the weapon's own row, sets whose rows are not there yet are left out."""
import collections, json
from pathlib import Path
import loot_merge
ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT/"data"                          # guns and strikes: DATA/nightwatch_ids.json, DATA/weapons/{nw,ar}_*.json
CFG = ROOT/"data/streams/loot.json"
T, W, C, S = "ItemTableParam", "EquipParamWeapon", "EquipParamCustomWeapon", "ShopLineupParam"
BOWGUNS = range(92310000, 92600000, 10000)   # bowguns and their variants (bowgun_stage.py): ids of ours only
SPECIAL = {4, 5}                 # 2x04xxx shields, 2x05xxx ranged only / staves / seals


def use(folder):
    """try data that is not live yet (data/guns_v2): its ids, guns and loot.json"""
    global DATA, CFG
    DATA = Path(folder); CFG = DATA/"loot.json" if (DATA/"loot.json").exists() else DATA/"streams/loot.json"


def numbers(x):
    if isinstance(x, dict): return set().union(*map(numbers, x.values())) if x else set()
    if isinstance(x, list): return set().union(*map(numbers, x)) if x else set()
    return {x} if type(x) is int else set()


def sets(has):
    """{set: [weapon ids]}; has(id) = the merged tables hold this weapon"""
    data = ROOT/"data/weapons"; read = lambda f: json.loads(f.read_text(encoding="utf-8-sig"))
    out = {"nightwatch": {w["weapon"] for w in read(DATA/"nightwatch_ids.json")["weapons"].values()} | {read(f)["weapon"]["id"] for g in ("nw_*.json", "ar_*.json") for f in (DATA/"weapons").glob(g)},
           "block": {read(f)["weapon"]["id"] for f in data.glob("mc_*.json")},
           "mhw": {read(f)["weapon"]["id"] for f in data.glob("mhw_*.json") if f.name != "mhw_weapon_stats.json"} | {w["id"] for w in read(data/"variants.json")["weapons"]}}
    out["mhw"] |= {i for i in BOWGUNS if has(i)}
    out["er"] = {w["id"] for w in read(data/"er_weapons.json")["weapons"]} - out["mhw"]
    f = data/"viking_ids.json"
    out["viking"] = {i for i in numbers(read(f)) if 92890000 < i < 93000000 and (i % 10000 == 0 or has(i))} if f.exists() else set()
    out["block"] -= out["viking"]          # their data files are called mc_vh_*.json
    missing = {k: sorted(i for i in v if not has(i)) for k, v in out.items()}
    return {k: sorted(set(v)-set(missing[k])) for k, v in out.items()}, {k: v for k, v in missing.items() if v}


def selectors(items, rarity, skip=()):
    """General tables whose entries are tables of single weapons of ONE rarity: {table: rarity}"""
    leaf = {i: {rarity.get(r["itemId"]) for r in rs if r["chanceWeight"] > 0} for i, rs in items.items()
            if rs and all(r["itemCategory"] == 6 for r in rs)}
    out = {}
    for i, rs in items.items():
        if not 2000000 <= i < 2300000 or i//1000 % 100 in SPECIAL or i % 10 == 8 or i in skip: continue
        rs = [r for r in rs if r["chanceWeight"] > 0]
        if len(rs) < 3 or any(r["itemCategory"] != 7 or r["itemId"] not in leaf or r["onlyForClass"] or r["eventFlagId"] for r in rs): continue
        found = collections.Counter(k for r in rs for k in leaf[r["itemId"]] if k is not None)
        tier = found.most_common(1)[0][0]
        if found[tier] < .9*sum(found.values()): continue
        out[i] = tier
    return out


def apply(D, schema, cfg=None):
    cfg = cfg or json.loads(CFG.read_text(encoding="utf8")); t, codec = D[T], schema(T); log = {}
    rarity = {i: schema(W).decode(r[2])["rarity"] for i, r in D[W].by_id.items()}
    custom = {i: rarity.get(schema(C).decode(r[2])["targetWeaponId"]) for i, r in D[C].by_id.items()}
    ours, missing = sets(lambda i: i in rarity and i in custom)
    if missing: print("loot: NOT IN THE TABLES YET, left out:", missing)
    every = {i for v in ours.values() for i in v}
    # 1. the older, smaller entries of single weapons go
    decode = lambda: [(r, codec.decode(r[2])) for r in t.rows]
    rows = decode(); own = {i for i in {r[0] for r, _ in rows} if i >= 460000000}
    items = collections.defaultdict(list)
    for r, f in rows: items[r[0]].append(f)
    single = {i for i in own if all(f["itemCategory"] == 6 and f["itemId"] in every for f in items[i])}
    keep = [r for r, f in rows if r[0] in own or not (f["itemCategory"] == 7 and f["itemId"] in single)]
    log["older entries replaced"] = len(t.rows)-len(keep); t.rows[:] = keep
    t.by_id.clear()
    for r in t.rows: t.by_id.setdefault(r[0], r)
    items = collections.defaultdict(list)
    for r in t.rows: items[r[0]].append(codec.decode(r[2]))
    left = {f["itemId"] for i, rs in items.items() if i in own for f in rs if f["itemCategory"] == 6 and f["itemId"] not in every and f["itemId"] >= 92000000}
    if left: raise SystemExit(f"loot: weapons of ours that belong to no set: {sorted(left)}")
    # 2. one table per rarity
    donor, group = t.by_id[loot_merge.LEAF_ROW], {}
    weight = lambda k, tier: cfg.get("sets_by_rarity", {}).get(str(tier), cfg["sets"])[k]
    up = {int(k): v for k, v in cfg.get("legendary_in", {}).items() if k != "help"}        # {rarity: {set: part of that set's rolls that are legendary}}
    for tier in range(4):
        here = {k: [i for i in v if rarity[i] == tier] for k, v in ours.items()}; here = {k: v for k, v in here.items() if v}
        if not here: continue
        key = cfg["tables"]+tier; total = sum(weight(k, tier) for k in here)
        if key in t.by_id: raise SystemExit(f"loot: table {key} is taken")
        for k, v in here.items():
            best = [i for i in ours[k] if rarity[i] == 3 and tier < 3]; part = up.get(tier, {}).get(k, 0) if best else 0
            for i, share in [(i, (1-part)/len(v)) for i in v]+[(i, part/len(best)) for i in best if part]:
                row = [key, donor[1], codec.encode(dict(itemCategory=6, itemId=i, chanceWeight=max(1, round(10000*weight(k, tier)/total*share))), donor[2]), b""]
                t.rows.append(row); t.by_id.setdefault(key, row)
        group[tier] = key; log[f"rarity {tier}"] = {k: len(v) for k, v in here.items()}
    # 3. one entry in every selector
    chosen = selectors(items, custom)
    first = {}
    for n, r in enumerate(t.rows): first.setdefault(r[0], n)
    new = []
    for i, tier in chosen.items():
        if tier not in group: continue
        s, total = cfg["share"][str(tier)], sum(f["chanceWeight"] for f in items[i] if f["chanceWeight"] > 0)
        new.append((first[i], [i, t.by_id[i][1], codec.encode(dict(itemCategory=7, itemId=group[tier], chanceWeight=max(1, round(total*s/(1-s))), quantity=1, onlyForClass=0, eventFlagId=0, weaponTypeDiscovery=-1), t.by_id[i][2]), b""]))
    for pos, row in sorted(new, key=lambda x: -x[0]): t.rows.insert(pos, row); t.by_id[row[0]] = row
    log["selectors"] = dict(collections.Counter(chosen.values()))
    # 4. merchants: the slots the weapon stream gave to our weapons, now shared by all sets of the same rarity
    shop = schema(S); slots = collections.defaultdict(list)
    for i, r in sorted(D[S].by_id.items()):
        f = shop.decode(r[2])
        if f["equipType"] == 6 and f["equipId"] in every: slots[rarity[f["equipId"]]].append((i, i//1000, f["eventFlag_forRelease"]))
    used, taken = collections.Counter(), set()
    for tier, v in sorted(slots.items()):
        pool = {i: weight(k, tier)/len([x for x in w if rarity[x] == tier]) for k, w in ours.items() for i in w if rarity[i] == tier}
        for i, where, flag in v:
            free = [w for w in pool if (w, where, flag) not in taken]
            w = min(free or pool, key=lambda w: ((used[w]+1)/pool[w], w)); used[w] += 1; taken.add((w, where, flag))
            D[S].by_id[i][2] = shop.encode(dict(equipId=w), D[S].by_id[i][2])
    log["merchant slots"] = {k: sum(used[i] for i in v) for k, v in ours.items()}
    # 5. call-ins: the slot is there (tools/nightwatch/data/stage_rows.py), its size comes from here
    ids = json.loads((DATA/"nightwatch_ids.json").read_text(encoding="utf-8")); mix = ids.get("strike_table") or ids["goods_leaves"]["ci_fallingstar"]+4
    for table, name in (("ItemLotParam_map", "chest"), ("ItemLotParam_enemy", "strong_enemy")):
        n, c, s = 0, schema(table), cfg["callins"][name]
        for r in D[table].by_id.values():
            f = c.decode(r[2]); at = [j for j in range(1, 9) if f[f"lotItemCategory0{j}"] == 7 and f[f"lotItemId0{j}"] == mix]
            if not at: continue
            rest = sum(f[f"lotItemBasePoint0{j}"] for j in range(1, 9) if j not in at)
            r[2] = c.encode({f"lotItemBasePoint0{at[0]}": max(1, round(rest*s/(1-s)))}, r[2]); n += 1
        log[f"call-in slots {name}"] = n
    return log
