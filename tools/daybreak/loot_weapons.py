"""Build and audit the Daybreak-only MHW acquisition paths."""
from collections import Counter, defaultdict
import json
from random import Random

from weapons_common import DB, ROOT
import weapon_mhw
from loot_damage import DONORS, TIERS, calibrate, require
import loot_merge
from regulation import Raw
from param_codec import schema_for

W, C, T, S = "EquipParamWeapon", "EquipParamCustomWeapon", "ItemTableParam", "ShopLineupParam"
LEAF = 460000000
REPORT = "## 2026-12-23 (Codex) Generated loot checks"


def roster():
    result = {}
    for path in weapon_mhw.datafiles():
        w = json.loads(path.read_text(encoding="utf8"))["weapon"]
        result[w["id"]] = (w["class"], 0, 1)
    for w in json.loads((ROOT/"data/weapons/variants.json").read_text(encoding="utf8"))["weapons"]:
        r = w["mhw"]["rarity"]
        require(1 <= r <= 12, w)
        result[w["id"]] = (w["class"], sum(r > x for x in (3, 6, 10)), r)
    require(len(result) == 31, "expected 31 MHW weapons")
    return result


def weapon_rows(out, db, weapons):
    keep = {r["id"]: r for r in out["rows"] if r["param"] == W}
    require(keep.keys() == weapons.keys(), "standalone roster differs")
    fields = ("rarity materialSetId reinforceTypeId reinforceShopCategory levelSyncCorrectId DerivationLevelType "
              "properStrength properAgility properMagic properFaith properLuck sellValue saleValue isEnhance "
              "reinforcePrice baseChangePrice").split()
    leaves = {}
    for index, (wid, (_, tier, _)) in enumerate(sorted(weapons.items())):
        donor = DONORS[tier]
        base = db.row(W, donor)
        changes = {k: base[k] for k in fields}
        changes.update({k: wid if v == donor else v for k, v in base.items() if k.startswith("originEquipWep")})
        keep[wid]["set"] = changes
        # Keep the moveset's own skill. All six effect slots come from the donor.
        out["rows"].append(dict(param=C, id=wid, copy_from=donor, **{"from": "daybreak"},
                                set=dict(targetWeaponId=wid, swordArtsTableId=-1)))
        leaf = leaves[wid] = LEAF + index
        out["rows"].append(dict(param=T, id=leaf, copy_from=450000000, **{"from": "daybreak"},
                                set=dict(itemCategory=6, itemId=wid, chanceWeight=100)))
    return leaves


def item_tables(raw, codec):
    result = defaultdict(list)
    for i, _, b, _ in raw.rows:
        r = codec.decode(b)
        if r["chanceWeight"] > 0:
            result[i].append(r)
    return result


def pools(out, items, weapons, leaves):
    # General, weighted A/B, low/middle/high, and untyped. Do not dilute class
    # discovery, elemental, ranged, shield, unique or scripted rewards.
    groups = {1: 0, 2: 1, 3: 2, 4: 3, 11: 0, 12: 0, 13: 0, 24: 1, 25: 1, 26: 1,
              51: 0, 52: 1, 53: 2, 61: 0}
    pools = {}
    for base in (2000000, 2100000, 2200000):
        for offset, tier in groups.items():
            key = base + offset
            rows = items.get(key)
            if not rows:
                continue
            require(all(r["itemCategory"] == 7 and not r["onlyForClass"] and not r["eventFlagId"]
                        and r["weaponTypeDiscovery"] == -1 for r in rows), key)
            choices = {c["itemId"] for r in rows for c in items[r["itemId"]] if c["itemCategory"] == 6}
            # One average existing choice per weapon, to the closest integer weight.
            total = sum(r["chanceWeight"] for r in rows)
            weight = round(total / len(choices))
            new = [dict(itemCategory=7, itemId=leaves[i], chanceWeight=weight)
                   for i, (_, t, _) in weapons.items() if tier == t]
            share = weight * len(new) / (total + weight * len(new))
            require(weight and 0 < share < 1/3, (key, share))
            out["edit"].append(dict(param=T, id=key, prepend=new))
            pools[key] = (tier, len(choices), weight, share)
    return pools


def shops(out, db, weapons):
    source = (DB/"event/common.emevd.dcx.js").read_text(encoding="utf8")
    require("RandomlySetEventFlagInRange(90000, 90022, ON)" in source, "merchant flag range changed")
    stock = defaultdict(list)
    for i in db[S].rows:
        r = db.row(S, i)
        if r["equipType"] != 6 or not 90000 <= r["eventFlag_forRelease"] <= 90022:
            continue
        target = db.row(C, r["equipId"])["targetWeaponId"]
        tier = db.row(W, target)["rarity"]
        stock[i//5000, tier].append((i, r["eventFlag_forRelease"], target))
    # Share duplicate offers, never the last offer of a native weapon. Balance
    # the indivisible slots across normal and Deep shops and across stock sets.
    used, per_set = Counter(), Counter()
    rng = Random(9210)
    for (shop, tier), slots in sorted(stock.items()):
        counts = Counter(w for _, _, w in slots)
        ids = [i for i, (_, n, _) in weapons.items() if n == tier]
        quota = min(len(slots)-len(counts), round(len(slots)*len(ids)/(len(counts)+len(ids))))
        rng.shuffle(slots)
        local, present = Counter(), set()
        for _ in range(quota):
            wid = min(ids, key=lambda i: (local[i], used[i], i))
            available = [(i, flag, w) for i, flag, w in slots if counts[w] > 1 and (wid, flag) not in present]
            i, flag, w = min(available, key=lambda s: (per_set[shop, s[1]], -counts[s[2]]))
            slots.remove((i, flag, w))
            counts[w] -= 1
            used[wid] += 1
            local[wid] += 1
            per_set[shop, flag] += 1
            present.add((wid, flag))
            out["edit"].append(dict(param=S, id=i, set=dict(equipId=wid)))
    require(used.keys() == weapons.keys(), ("missing merchant offers", weapons.keys()-used.keys()))
    return used


def reachable(db, items, name, weapons):
    """Walk only positive lot slots and positive table edges, independent of the build plan."""
    reached, visited = set(), set()
    def walk(key):
        if key in visited:
            return
        visited.add(key)
        for r in items.get(key, []):
            if r["itemCategory"] == 7:
                walk(r["itemId"])
            elif r["itemCategory"] == 6 and r["itemId"] in weapons:
                reached.add(r["itemId"])
    for i in db[name].rows:
        r = db.row(name, i)
        for j in range(1, 9):
            if r[f"lotItemCategory0{j}"] == 7 and r[f"lotItemBasePoint0{j}"] > 0:
                walk(r[f"lotItemId0{j}"])
    require(reached == weapons.keys(), (name, "unreachable", weapons.keys()-reached))
    return visited


def verify(out, db, game, ours, weapons, tables, schemas, groups):
    original_weapons = Raw(ours.e[W].data).by_id
    src_ids = {(src, name): Raw(src.e[name].data).by_id for src in (game, ours) for name in (C, T)}
    # Apply exactly the rows the lead will encode, pack, then inspect the readback.
    for r in out["rows"]:
        name, key = r["param"], r["id"]
        if name not in tables:
            continue
        t = tables[name]
        require(key not in t.by_id, (name, key))
        if name in (C, T):
            for src in (game, ours):
                require(key not in src_ids[src, name], (name, key, "collision"))
        parent = original_weapons[r["copy_from"]] if r["from"] == "ours" else t.by_id[r["copy_from"]]
        row = [key, parent[1], schemas[name].encode(r["set"], parent[2]), parent[3]]
        t.rows.append(row)
        t.by_id[key] = row
    for r in out["edit"]:
        if r["param"] == T:
            loot_merge.prepend(tables, schemas.__getitem__, r)
        else:
            row = tables[S].by_id[r["id"]]
            row[2] = schemas[S].encode(r["set"], row[2])
    for name, t in tables.items():
        back = Raw(t.pack())
        require(back.rows == sorted(t.rows, key=lambda r: r[0]), f"{name} roundtrip")
        tables[name] = back

    def read(name, key):
        return schemas[name].decode(tables[name].by_id[key][2])
    effects = Raw(db.e["AttachEffectTableParam"].data).by_id
    levels = []
    for wid, (_, tier, rarity) in weapons.items():
        w, c = read(W, wid), read(C, wid)
        levels.append((rarity, w["rarity"]))
        require(w["rarity"] == tier and (rarity != 12 or tier == 3), wid)
        require(w["reinforceTypeId"] == (0, 200, 300, 400)[tier] and
                w["materialSetId"] == (0, 100, 200, -1)[tier], wid)
        require(c["targetWeaponId"] == wid and c["weaponLevel"] == 0, wid)
        for k in range(1, 7):
            effect = c[f"attachEffectTableId_{k}"]
            require(effect == -1 or effect in effects, (wid, effect))
    ordered = [tier for _, tier in sorted(levels)]
    require(ordered == sorted(ordered), "rarity inversion")
    items = item_tables(tables[T], schemas[T])
    for key, (tier, _, weight, _) in groups.items():
        found = set()
        for entry in items[key]:
            leaf = entry["itemId"]
            if LEAF <= leaf < LEAF+31:
                child, = items[leaf]
                require(child["itemCategory"] == 6 and entry["chanceWeight"] == weight and
                        child["itemId"] not in found, key)
                found.add(child["itemId"])
        require(found == {i for i, (_, t, _) in weapons.items() if t == tier}, key)
    for name in ("ItemLotParam_map", "ItemLotParam_enemy"):
        reachable(db, items, name, weapons)
    offers = set()
    for i in tables[S].by_id:
        r = read(S, i)
        if r["equipType"] == 6 and r["equipId"] in weapons:
            old = db.row(S, i)
            original = db.row(C, old["equipId"])["targetWeaponId"]
            require(db.row(W, original)["rarity"] == weapons[r["equipId"]][1], i)
            offers.add(r["equipId"])
    require(offers == weapons.keys(), "merchant reachability")


def build(out, db, game, ours):
    weapons = roster()
    factors, report = calibrate(db, game, weapons)
    tables = {n: Raw(db.e[n].data) for n in (T, W, C, S)}
    schemas = {n: schema_for(ROOT, "NR", n, db.v) for n in tables}
    leaves = weapon_rows(out, db, weapons)
    groups = pools(out, item_tables(tables[T], schemas[T]), weapons, leaves)
    offers = shops(out, db, weapons)
    verify(out, db, game, ours, weapons, tables, schemas, groups)
    line = (f"31/31 positive map, enemy and shop paths. {len(groups)} general pools, "
            f"{offers.total()} shop slots. Four PARAM pack/readbacks passed. "
            f"{sum(len(a)*15 for a in factors.values())} damage checks passed.")
    print("ok  ", line)
    result = [REPORT, "", line, "",
              "MHW tiers 1–3, 4–6, 7–10 and 11–12. Starters count as 1. "
              "Weapons use new single-weapon category 6 leaves under the same category 7 rarity selectors. "
              "Weight is the mean per distinct positive custom ID, rounded. Original entries stay intact. "
              "Specialized and class-only rolls stay specialized. Merchants share repeated same-tier offers. "
              "No last copy removed. Integer slots limit exact equality, especially Common across normal and Deep.", "",
              "| General pool | Tier | Existing choices | Weight each | Combined share |", "|---|---|---:|---:|---:|",
              *[f"| {i} | {TIERS[t]} | {n} | {w} | {s:.1%} |" for i,(t,n,w,s) in sorted(groups.items())], "",
              *report, "", "### Lead integration", "",
              "Insert these four lines at the top of the edit loop in tools/daybreak/regulation.py. "
              "The prepend edits add sibling records. The existing single-row set handler cannot consume them.", "",
              "```python", 'if "prepend" in r:', "    import loot_merge",
              '    c["loot"] += loot_merge.prepend(D, schema, r)', "    continue", "```", "",
              "Rebuild rows only with `tools/.venv/Scripts/python.exe tools/daybreak/weapons_rows.py`. "
              "Ship root/data/weapons/daybreak_damage.json with the rebuilt DLL via the lead addon builder. "
              "Its absence preserves standalone damage. The model assumes the right-hand item ID includes the "
              "reinforcement offset and reads PlayerGameData +0x68. Verify upgrading, flask restoration and actual "
              "hit rates in game. No launch or install by this stream.", ""]
    return factors, "\n".join(result)

