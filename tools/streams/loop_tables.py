"""Rare bosses, camps and items become more frequent with every loop: the data of src/poopreign/loop_tables.cpp.

    tools/.venv/Scripts/python.exe tools/streams/loop_tables.py [--lead folder with regulation.bin] [--out folder]

Run it AFTER regulation.py: it reads the finished regulation (its values are what the DLL finds in memory).
Writes <out>/root/data/poopreign/loop_tables.json and adds the four tables to params.json beside it (default out: extracted/streams/loop).
Curves and the lists of what is rare: data/streams/loop_rare.json."""
import argparse, collections, json, re, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]; sys.path[:0] = [str(ROOT/"tools/streams"), str(ROOT/"tools/poopreign")]
import loot_check, loot_imports, regulation as R, runs_great_hollow as hollow  # noqa: E402
HK = ROOT/"extracted/streams/hk/root/data/poopreign/hk_manifest.json"
ENC = ROOT/"extracted/streams/encounters/root/data/poopreign/native_manifest.json"
FIELDS = {"LotResultPlayAreaParam": ("patternId", "bossId1", "bossId2", "extraBossId1", "extraBossId2"),
          "LotResultSmallBaseAndSpot": ("patternId", "smallBaseMapId", "variationId"),
          "ItemLotParam_map": tuple(f"lotItem{k}0{j}" for k in ("BasePoint", "Id") for j in range(1, 9)),
          "ItemLotParam_enemy": tuple(f"lotItem{k}0{j}" for k in ("BasePoint", "Id") for j in range(1, 9)),
          "EquipParamCustomWeapon": ("targetWeaponId", "swordArtsTableId", "attachEffectTableId_1", "attachEffectTableId_2", "attachEffectTableId_3", "magicTableId_1",
                                     "magicTableId_2", "attachEffectTableId_4", "attachEffectTableId_5", "attachEffectTableId_6"),
          "ShopLineupParam": ("equipId", "value", "sellQuantity", "setNum", "eventFlag_forRelease")}
SHOPS = tuple(map(int, re.search(r"^SHOPS = \(([\d, ]+)\)", (ROOT/"tools/nightwatch/data/stage_rows.py").read_text(encoding="utf8"), re.M)[1].split(",")))   # merchant stocks with crystal tears
SHOP_STEP = 1000
SHOP_IDS, SETS, TEARS = {i for s in SHOPS for i in range(s, s+SHOP_STEP)}, range(90000, 90021), range(11000, 11100)
read = lambda p: json.loads(Path(p).read_text(encoding="utf-8-sig"))


def hardest(rated, part):
    """ids of the hardest `part` of {id: rating}; equal ratings stay together"""
    order = sorted(rated.values(), reverse=True)
    if not order: return []
    limit = order[max(0, round(len(order)*part)-1)]
    return sorted(i for i, r in rated.items() if r >= limit)


def nights(t, cfg, manifest):
    gh = hollow.patterns(t); rows = {i: r for i, r in t.table("LotResultPlayAreaParam").items() if r["patternId"] not in gh}
    members, rating = collections.defaultdict(set), {}
    for e in manifest:
        if e["category"] == "night_boss":
            m = int(e["map"][1:3])*100+int(e["map"][4:6]); rating[m] = e["difficulty"]; members[m] |= {x["registry"] for x in e["members"]}
    flat = {a["map"]: a["boss"] for a in read(ROOT/"data/streams/hk_arenas.json")["night"]}; rare = []
    pools = [{r[f"bossId{n}"] for r in rows.values()} for n in (1, 2)]
    if pools[0] & pools[1]: raise SystemExit(f"a boss map stands on both nights: {pools[0] & pools[1]}")
    for n, pool in enumerate(pools, 1):
        pick = set(hardest({m: rating[m] for m in pool if m in rating}, cfg["rare_part"])) | set(cfg["rare_native"][str(n)])
        pick |= {m for m in pool if members[m] & set(cfg["rare_registry"]) or flat.get(m) in cfg["rare_2d"]}
        if pick-pool: raise SystemExit(f"night {n}: rare bosses without a layout: {pick-pool}")
        rare.append(sorted(pick))
    unknown = set(cfg["rare_2d"])-{flat.get(m) for p in rare for m in p}
    if unknown: raise SystemExit(f"loop_rare.json names bosses that do not exist: {unknown}")
    same = {frozenset(p) for p in cfg["apart"]}; apart = {tuple(p) for p in cfg["apart_native"]}
    apart |= {(a, b) for a in pools[0] for b in pools[1] if members[a] & members[b] or any({x, y} in same for x in members[a] for y in members[b])}
    for i, r in rows.items():
        both = {(a, b) for a in (r["bossId1"], r["extraBossId1"]) for b in (r["bossId2"], r["extraBossId2"])} & apart
        if both and (r["extraBossId1"], r["extraBossId2"]) not in both: print(f"   layout {i} holds {both} as built: the shuffle does not mend it, encounters_stream.py must")
    zero = lambda v: max(0, v)
    return dict(upgrade=cfg["upgrade"], rare=rare, apart=sorted(apart),
                layouts=[[i, r["bossId1"], r["bossId2"], zero(r["extraBossId1"]), zero(r["extraBossId2"])] for i, r in sorted(rows.items())]), rating, members, flat


def sites(t, cfg, manifest):
    gh = hollow.patterns(t); lots = collections.defaultdict(list)
    for i, r in sorted(t.table("LotResultSmallBaseAndSpot").items()):
        if r["patternId"] not in gh: lots[r["smallBaseMapId"]].append([i, r["patternId"], r["variationId"]])
    chief = collections.defaultdict(dict); kind = {}
    for e in manifest:
        if e["run_role"] in ("camp", "field"):
            s, v = int(e["map"][1:3])*100+int(e["map"][4:6]), e["members"][0]["variation"]; kind[s] = e["run_role"]
            chief[s][v] = max(chief[s].get(v, 0), e["difficulty"])
    rare = {(s, v) for role in ("camp", "field") for s, v in hardest({(s, v): d for s, vs in chief.items() if kind[s] == role for v, d in vs.items()}, cfg["rare_part"])}
    out = []
    for s, vs in sorted(chief.items()):
        ours = sorted(vs); count = collections.Counter((p, v) for _, p, v in lots[s] if v in vs)
        if set(vs)-{v for _, _, v in lots[s]}: raise SystemExit(f"site {s}: a variation of ours has no lot")
        if count and max(count.values()) > 1: raise SystemExit(f"site {s}: a variation of ours stands twice in a layout")
        out.append(dict(site=s, ours=ours, rare=[v for v in ours if (s, v) in rare], lots=lots[s]))
    return dict(upgrade=cfg["upgrade"], list=out)


def coop(t, night, site):
    """2D fights do not run with two players: their night maps, and every evergaol lot that holds one with the 3D variations that may
    stand there instead: [row, pattern, site, own variation, [options]]. Great Hollow is not written, so it must not hold any."""
    hosts = read(HK)["hosts"]; code = lambda h: int(h["map"][1:3])*100+int(h["map"][4:6]); flat = {code(h) for h in hosts if h["kind"] == "night"}; gaol = collections.defaultdict(set)
    for h in hosts:
        if h["kind"] == "evergaol": gaol[code(h)].add(h["variation"])
        elif h["kind"] != "night": raise SystemExit(f"co-op: unknown kind of 2D fight: {h['kind']}")
    if flat != {a["map"] for a in read(ROOT/"data/streams/hk_arenas.json")["night"]}: raise SystemExit("co-op: hk_manifest.json and hk_arenas.json disagree")
    gh = hollow.patterns(t); written = {l[0] for l in night["layouts"]}
    for i, r in t.table("LotResultPlayAreaParam").items():
        if {r["extraBossId1"], r["extraBossId2"]} & flat or (i not in written and {r["bossId1"], r["bossId2"]} & flat): raise SystemExit(f"co-op: layout {i} holds a 2D fight the loop does not write")
    for n in (1, 2):
        if not {l[n] for l in night["layouts"]}-flat: raise SystemExit(f"co-op: night {n} has no 3D boss")
    if both := {s["site"] for s in site["list"]} & set(gaol): raise SystemExit(f"co-op: the loop writes evergaols with 2D fights: {both}")
    lots = collections.defaultdict(list); here = collections.defaultdict(set); out = []
    for i, r in sorted(t.table("LotResultSmallBaseAndSpot").items()):
        s, v = r["smallBaseMapId"], r["variationId"]
        if s in flat: raise SystemExit(f"co-op: lot {i} holds a night map")
        if s not in gaol: continue
        if r["patternId"] in gh and v in gaol[s]: raise SystemExit(f"co-op: lot {i} of the Great Hollow holds a 2D fight")
        lots[s].append((i, r["patternId"], v)); here[s, r["patternId"]].add(v)
    for s, rows in sorted(lots.items()):
        solid = {v for _, _, v in rows}-gaol[s]
        for i, p, v in rows:
            if v not in gaol[s]: continue
            options = sorted(solid-here[s, p])
            if len(options) < len(here[s, p] & gaol[s]): raise SystemExit(f"co-op: evergaol {s} has too few 3D fights for layout {p}")
            out.append([i, p, s, v, options])
    return dict(nights=sorted(flat), evergaols=out)


ENEMY_GROUPS = ["nightreign", "eldenring", "ds1", "ds2", "ds3", "bloodborne", "sekiro", "lotf", "mhw", "ror2", "hd2", "minecraft", "valheim", "hollowknight", "silksong", "terraria", "memes"]
WEAPON_GROUPS = ["base", "nightwatch", "strikes", "mhw", "minecraft", "valheim", "eldenring"]   # both: the bit order of src/poopreign/codex.hpp
PREFIX = {"er": "eldenring", "nr": "nightreign", "vanilla": "nightreign", "tung": "memes", "granny": "memes", "encounter": "memes"}
CUSTOM = ("targetWeaponId", "swordArtsTableId", "attachEffectTableId_1", "attachEffectTableId_2", "attachEffectTableId_3", "magicTableId_1", "magicTableId_2",
          "attachEffectTableId_4", "attachEffectTableId_5", "attachEffectTableId_6")


def groups(t, manifest, night, site):
    """Which game everything comes from (the codex menu switches games off): bit masks over ENEMY_GROUPS / WEAPON_GROUPS.
    nights {map: [boss, opening wave]}, sites {site: {variation: mask}}, custom: rows of ours and the ordinary weapon that stands in."""
    bit = lambda g: 1 << ENEMY_GROUPS.index(g); of = lambda registry: bit(PREFIX.get(p := registry.split(".")[0], p)); code = lambda m: int(m[1:3])*100+int(m[4:6])
    game = loot_check.Tables(R.GAME); native = {r[f"bossId{n}"] for r in game.table("LotResultPlayAreaParam").values() for n in (1, 2)}
    boss, wave = collections.Counter(), collections.Counter(); maps = {m for l in night["layouts"] for m in l[1:3]}; places = collections.defaultdict(dict)
    for e in manifest:
        mask = 0
        for x in e["members"]: mask |= of(x["registry"])
        if e["category"] == "night_boss": boss[code(e["map"])] |= mask
        elif e["category"] == "night_wave": wave[code(e["map"])] |= mask
        elif e["run_role"] in ("camp", "field"): v = e["members"][0]["variation"]; places[code(e["map"])][v] = places[code(e["map"])].get(v, 0) | mask
    flat = lambda name: bit(name.split("_")[0] if name.startswith(("silksong_", "terraria_")) else "hollowknight")
    for a in read(ROOT/"data/streams/hk_arenas.json")["night"]: boss[a["map"]] = flat(a["boss"])
    for h in read(HK)["hosts"]:
        if h["kind"] == "evergaol": places[code(h["map"])][h["variation"]] = flat(h["boss"])
    own = {(r["smallBaseMapId"], r["variationId"]) for r in game.table("LotResultSmallBaseAndSpot").values()}
    for s in site["list"]:
        for v in {l[2] for l in s["lots"]}-set(s["ours"]): 
            if (s["site"], v) not in own: raise SystemExit(f"codex: site {s['site']} variation {v} is neither ours nor the game's")
            places[s["site"]][v] = bit("nightreign")
    if stray := sorted(m for m in maps if not boss[m] and m not in native): raise SystemExit(f"codex: night maps that are neither ours nor the game's: {stray}")
    nights = {m: [boss[m] or bit("nightreign"), wave[m]] for m in sorted(maps)}
    for n in (1, 2):
        if not any(nights[l[n]] == [1, 0] for l in night["layouts"]): raise SystemExit(f"codex: night {n} has no plain base game boss to fall back on")
    rarity = {i: r["rarity"] for i, r in t.rows("EquipParamWeapon")}; custom = dict(t.rows("EquipParamCustomWeapon"))
    ours, _ = loot_imports.sets(lambda i: i in rarity and i in custom); used = {r["itemId"] for _, r in t.rows("ItemTableParam") if r["itemCategory"] == 6}
    kinds = {"nightwatch": "nightwatch", "block": "minecraft", "mhw": "mhw", "viking": "valheim", "er": "eldenring"}; every = {i for v in ours.values() for i in v}; rows = []; pool = collections.defaultdict(list)
    for i in sorted(used-every):
        r = custom.get(i)
        if r and r["targetWeaponId"] in rarity and r["targetWeaponId"] < 90000000: pool[rarity[r["targetWeaponId"]]].append(i)
    for k, ids in sorted(ours.items()):
        for n, i in enumerate(ids):
            plain = pool[rarity[i]]; other = custom[plain[(n*37+len(k)*11) % len(plain)]]
            rows += [[WEAPON_GROUPS.index(kinds[k]), i, f, custom[i][f], other[f]] for f in CUSTOM if custom[i][f] != other[f]]
    strikes = set(read(loot_imports.DATA/"nightwatch_ids.json")["goods"].values()); shop = {i: r for i, r in t.table("ShopLineupParam").items() if i in SHOP_IDS and r["equipType"] == 3}
    tears = sorted({r["equipId"] for r in shop.values() if r["equipId"] in TEARS}); offers = [i for i, r in sorted(shop.items()) if r["equipId"] in strikes]
    stalls = [x for n, i in enumerate(offers) for x in ([i, "equipId", shop[i]["equipId"], tears[n % len(tears)]], [i, "value", shop[i]["value"], 5000])]
    print("codex: night maps per game", {g: sum(bool((b | w) & bit(g)) for b, w in nights.values()) for g in ENEMY_GROUPS}, "| weapon fields", len(rows), "| strike offers", len(offers))
    return dict(enemies=ENEMY_GROUPS, weapons=WEAPON_GROUPS, nights={str(k): v for k, v in nights.items()}, sites={str(k): {str(a): b for a, b in sorted(v.items())} for k, v in sorted(places.items())}, custom=rows, stalls=stalls)


def loot(t, cfg):
    rarity = {i: r["rarity"] for i, r in t.rows("EquipParamWeapon")}; custom = {i: rarity.get(r["targetWeaponId"]) for i, r in t.rows("EquipParamCustomWeapon")}
    items = collections.defaultdict(list)
    for i, r in t.rows("ItemTableParam"):
        if r["chanceWeight"] > 0: items[i].append(r)
    ids = read(loot_imports.DATA/"nightwatch_ids.json"); strike = ids.get("strike_table") or ids["goods_leaves"]["ci_fallingstar"]+4; memo = {}
    def mix(category, i, depth=0):
        if category == 6: return {custom.get(i): 1.}
        if category == 2: return {rarity.get(i-i % 10000, rarity.get(i)): 1.}
        if category != 7: return {None: 1.}
        if depth > 12: raise SystemExit(f"loot: table loop at {i}")
        if i not in memo:
            out = collections.Counter(); total = sum(r["chanceWeight"] for r in items[i])
            for r in items[i]:
                for k, p in mix(r["itemCategory"], r["itemId"], depth+1).items(): out[k] += p*r["chanceWeight"]/total
            memo[i] = dict(out)
        return memo[i]
    weights = {}
    for name in ("ItemLotParam_map", "ItemLotParam_enemy"):
        weights[name] = []
        for i, r in sorted(t.table(name).items()):
            slots = [(j, r[f"lotItemBasePoint0{j}"], r[f"lotItemCategory0{j}"], r[f"lotItemId0{j}"]) for j in range(1, 9) if r[f"lotItemBasePoint0{j}"] > 0]; tiers = {}
            for j, _, c, x in slots:
                m = mix(c, x); k = max(m, key=m.get) if m else None; tiers[j] = "strike" if (c, x) == (7, strike) else k if m and m[k] >= .85 else None
            if len(slots) < 2: continue
            low = any(k in (0, 1, None) for k in tiers.values())
            for j, own, _, _ in slots:
                kind = {2: 0 if low else None, 3: 1, "strike": 2}.get(tiers[j])
                if kind is not None: weights[name].append([i, j, own, kind])
    return dict(factor=cfg["factor"], weights=weights)


def shops(t, cfg):
    """[from loop, table, row, field, own value, new value]"""
    ids = read(loot_imports.DATA/"nightwatch_ids.json"); strikes = set(ids["goods"].values())-{ids["goods"][k] for k in ids.get("retired_goods", [])}; out = []; report = []
    rows = {i: r for i, r in t.table("ShopLineupParam").items() if i in SHOP_IDS and r["eventFlag_forRelease"] in SETS}
    offers = {i: r for i, r in rows.items() if r["equipType"] == 3 and r["equipId"] in strikes}; price = {r["equipId"]: r["value"] for r in offers.values()}
    shelf = sorted(price)
    for n, shop in enumerate(SHOPS):
        have = {r["eventFlag_forRelease"] for i, r in offers.items() if i//SHOP_STEP == shop//SHOP_STEP}
        tears = {i: r for i, r in rows.items() if i//SHOP_STEP == shop//SHOP_STEP and r["equipType"] == 3 and r["sellQuantity"] == 1 and r["value"] == 5000 and r["equipId"] in TEARS and r["eventFlag_forStock"] > 0}
        left = collections.Counter(r["equipId"] for r in tears.values()); chosen = []
        for m, flag in enumerate(sorted(set(SETS)-have, key=lambda f: (f*7) % 23)):
            slot = next((i for i in sorted(tears, reverse=True) if tears[i]["eventFlag_forRelease"] == flag and left[tears[i]["equipId"]] > 1), None)
            if slot is None or len(chosen) >= cfg["extra_sets"][-1]: continue
            left[tears[slot]["equipId"]] -= 1; chosen.append((slot, shelf[(3*m+n) % len(shelf)]))
        for k, (slot, key) in enumerate(chosen):
            start = next(l for l, extra in enumerate(cfg["extra_sets"], 1) if extra > k)
            for field, value in (("equipId", key), ("value", price[key])): out.append([start, "ShopLineupParam", slot, field, rows[slot][field], value])
        report.append((shop, len(have), len(chosen)))
    return out, report


def params(t):
    """what src/game/params.cpp needs to find and check the tables in memory: only the fields we read or write"""
    out = {}
    for name, fields in FIELDS.items():
        raw = R.Raw(t.data[name]); schema = R.schema_for(ROOT, "NR", name, t.version); ids = [r[0] for r in raw.rows]; known = schema.fields
        if len(ids) != len(set(ids)): raise SystemExit(f"{name}: ids occur twice")
        d = {f: dict(offset=known[f].offset, type=known[f].kind) for f in fields}
        checks = [dict(row=i, field=f, value=v) for i in ids[::max(1, len(ids)//12)] for f in fields[:4] for v in [schema.decode(raw.by_id[i][2])[f]]]
        if not any(c["value"] not in (0, -1) for c in checks): raise SystemExit(f"{name}: nothing to check")
        out[name] = dict(row_size=raw.size, fingerprint=dict(count=len(ids), first=ids[:16], last=ids[-1]), fields=d, checks=checks)
    return out


def main(lead, out):
    t = loot_check.Tables(lead); cfg = read(ROOT/"data/streams/loop_rare.json"); manifest = read(ENC)["encounters"]
    night, rating, members, flat = nights(t, cfg["nights"], manifest); site = sites(t, cfg["sites"], manifest); drops = loot(t, cfg["loot"]); swaps, stock = shops(t, cfg["shops"]); solid = coop(t, night, site); codex = groups(t, manifest, night, site)
    top = max(r[2] for rows in drops["weights"].values() for r in rows)
    if top > 30000: raise SystemExit(f"loot: a weight of {top} leaves no room")
    data = out/"root/data/poopreign"; data.mkdir(parents=True, exist_ok=True); p = read(data/"params.json"); p["params"].update(params(t))
    dump = lambda f, j, **k: f.write_text(json.dumps(j, **k)+"\n", encoding="utf8", newline="\n")
    dump(data/"loop_tables.json", dict(comment="Generated by tools/streams/loop_tables.py from the finished regulation. Curves: data/streams/loop_rare.json.", nights=night, sites=site, loot=drops, shops=swaps, coop=solid, codex=codex), separators=(",", ":"))
    dump(data/"params.json", p, indent=1)
    print(f"nights: {len(night['layouts'])} layouts, rare {[len(x) for x in night['rare']]} of {[len({r[n] for r in night['layouts']}) for n in (1, 2)]}, pairs kept apart {night['apart']}")
    print(f"   rare night 1: {[(m, sorted(members[m]) or flat.get(m, 'native'), rating.get(m)) for m in night['rare'][0]]}\n   rare night 2: {[(m, sorted(members[m]) or flat.get(m, 'native'), rating.get(m)) for m in night['rare'][1]]}")
    print(f"sites: {len(site['list'])}, with rare variations {sum(bool(s['rare']) for s in site['list'])}, rare variations {sum(len(s['rare']) for s in site['list'])} of {sum(len(s['ours']) for s in site['list'])}")
    print("loot:", {k: dict(collections.Counter(("rare", "legendary", "strike")[r[3]] for r in v)) for k, v in drops["weights"].items()}, "largest weight", top)
    print(f"co-op: {len(solid['nights'])} night maps and {len(solid['evergaols'])} evergaol lots with a 2D fight")
    print("shops (merchant, stocks with a strike, more later):", stock); print("written:", data)


if __name__ == "__main__":
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter); a.add_argument("--lead", type=Path, default=ROOT/"extracted/streams/lead"); a.add_argument("--out", type=Path, default=ROOT/"extracted/streams/loop"); a = a.parse_args()
    main(a.lead, a.out)
