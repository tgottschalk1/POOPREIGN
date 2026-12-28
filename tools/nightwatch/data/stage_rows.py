"""Regulation rows and texts of the guns, strikes and retired call-ins (docs/GUNS_V2.md) -> {rows.json, names.json, REPORT.json}.

    tools/.venv/Scripts/python.exe tools/nightwatch/data/make_ids.py            # proves the ids free
    tools/.venv/Scripts/python.exe tools/nightwatch/data/make_weapons.py
    tools/.venv/Scripts/python.exe tools/nightwatch/data/stage_rows.py          # data/guns_v2 -> extracted/nightwatch/data_v2
    all three with `--data data`: the live data -> extracted/nightwatch/data

Row format of tools/streams/regulation.py; run after weapons_stream.py + bowgun_stage.py (the weapon pools are read from their rows).
Every row is encoded and decoded with regulation.py's own schema; links are followed; the whole set is applied to copies of the base build
tables, packed and read back. Nothing outside that output folder is written."""
import collections, json, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT/"tools/streams"))
sys.path.insert(1, str(ROOT/"tools/weapons"))
import loot_merge  # noqa: E402
import place  # noqa: E402
from bonus import bonus  # noqa: E402
import regulation as R  # noqa: E402
from loot_damage import DONORS  # noqa: E402
from param_codec import schema_for  # noqa: E402

OUT = place.ROWS
IDS = json.loads((place.DATA/"nightwatch_ids.json").read_text(encoding="utf-8"))
SOURCES = json.loads((Path(__file__).parent/"loot_sources.json").read_text())
TEMPLATE = 12000000                                   # the bowguns' template weapon
SHOT = (105000000, 20000000, 20000000)                # their donors: behaviour, straight bullet, attack
LOB, BLAST = 10030000, 10030001                       # a stock thrown pot: carrier -> area bullet (rockets)
ROCKET_BLAST = {"nw_kilnmouth": (87001000, 800140), "ar_kingsfall": (30900001, 460000)}  # explosive barrel; the largest amber blast. Started by the DLL where its rocket bursts
STILL = dict(isHitBothTeam=0, HitBulletID=-1, spEffectIDForShooter=-1, **{f"spEffectId{i}": -1 for i in range(5)}, intervalCreateBulletId=-1, createLimitGroupId=0, EmittePosType=0, FollowType=0, launchConditionType=0,
             isPenetrateMap=1, isPenetrateChr=1, isPenetrateObj=1, gravityInRange=0., gravityOutRange=0., homingAngle=0, numShoot=1, sfxId_Hit=-1,
             initVellocity=0., maxVellocity=0., minVellocity=0., dist=0., life=.8, spreadTime=.1)      # as the strikes' blasts
MIX = IDS["strike_table"]                             # one table with the eight strikes
CALLIN_SHARE = 0.03                                   # only a first size: loot_imports.py sets it from loot.json
RETIRED = set(IDS["retired_goods"])
STRIKES = {k: v for k, v in json.loads((place.DATA/"nightwatch_callins.json").read_text(encoding="utf-8"))["callins"].items() if k not in RETIRED}
MIX_WEIGHTS = {k: {2: 15, 3: 9}[v["rarity"]] for k, v in STRIKES.items()}
PRICE = {2: 12000, 3: 18000}                          # runes; the tear costs 5000, an epic weapon 42000 to 50000
SHOPS = (1000, 3000, 5000)     # the merchant stocks that sell crystal tears, 1000 ids each (loot_weapons.py); each shows ONE of the sets 90000-90020, drawn per expedition
STOCK_SETS = (90001, 90003, 90005, 90008, 90010, 90012, 90015, 90018)      # 8 of the 21 sets offer a strike; no tear loses more than three of its seven rows

GOODS = {
    "st_skylance": ("Skyfire Lance", "Calls a burning beam that hunts nearby foes",
        "A signal beacon with a cracked red lens.\nThrow it, and a pillar of fire comes down from the clouds and walks from foe to foe.\n\n"
        "Those below swore that the sun had come looking for someone.", 3),
    "st_titan": ("Titan Barrage", "Calls fifteen huge shells down around the beacon",
        "A signal beacon, scorched by the last one to use it.\nHeavy shells fall at random around it for a good while. Choose the place, not the target.\n\n"
        "The ground remembers each of them.", 2),
    "st_marching": ("Marching Thunder", "Calls rows of shells that walk away from the thrower",
        "A signal beacon with an arrow scratched into its casing.\nRow after row of shells marches onward from it, away from the hand that threw it.\n\n"
        "Follow at a walking pace, and mind the last step.", 2),
    "st_judgement": ("Judgement Spike", "Calls one shot from the sky on the strongest foe nearby",
        "A signal beacon sealed with black wax.\nA single shot falls upon the strongest foe near it, and breaks its stance.\n\n"
        "No appeal has ever been heard.", 3),
    "st_ironrain": ("Iron Rain", "Calls rapid fire from the sky upon the beacon",
        "A signal beacon that rattles when shaken.\nFor a few breaths, small shells hammer the ground around it without a pause.\n\n"
        "An umbrella was tried once.", 2),
    "st_widowbell": ("Widowbell", "Calls one very heavy bomb upon the beacon",
        "A signal beacon with a small bell tied to it.\nOne great bomb falls, lies still for a moment, and then takes everything around it.\n\n"
        "It tolls a single time.", 3),
    "st_scatter": ("Scatterwing", "Calls a run of small bombs across a wide strip",
        "A signal beacon with a feather painted on it.\nSmall bombs are scattered across the path of the thrower, best against a crowd.\n\n"
        "A flock that lands all at once.", 2),
    "st_talon": ("Talon Volley", "Calls three rockets that steer to the largest foe",
        "A signal beacon with three notches in its rim.\nThree rockets dive at the largest foe near it, and seldom miss.\n\n"
        "Big prey is only easier to see.", 2),
    "ci_fallingstar": ("Falling Star", "Calls one star down upon the beacon",
        "A brass beacon with a moth asleep under its glass.\nThrow it, then stand well away. After a short while a single star falls where it lies.\n\n"
        "The guild once kept a ledger of the stars it had borrowed. No column was ruled for returning them.", 2),
    "ci_ploughline": ("Ploughline", "Calls a furrow of blasts, leading away from the thrower",
        "A beacon weighted at one end, so that it always lands pointing onward.\nSeven blasts follow it in a straight furrow, away from the hand that threw it.\n\n"
        "The night was a field to them. They left it turned, and nothing was sown.", 2),
    "ci_lantern": ("Watchful Lantern", "Calls a standing lamp that shoots nearby foes",
        "A folded lamp-post no longer than a forearm.\nSet down, it stands for a while and spits embers at whatever comes nearest.\n\n"
        "It has never been taught to tell a wolf from a widow. It is only taught to spare its own.", 2),
    "ci_hearth": ("Hearth Cache", "Calls a brazier that mends allies and refills Nightwatch guns",
        "A sealed coal-box bearing the guild's mark.\nIts brazier burns briefly, closing wounds nearby and filling the empty chambers of Nightwatch guns.\n\n"
        "Every round began at such a fire. A few of them ended at one, too.", 1)}


GUNS_ONLY = "--guns-only" in sys.argv
if GUNS_ONLY: OUT = OUT.parent/"guns_only/data"


class Tables:
    def __init__(self):
        self.data, self.version = R.tables(R.DB)
        self.raw, self.codec = {}, {}
    def __getitem__(self, n):
        if n not in self.raw: self.raw[n] = R.Raw(self.data[n])
        return self.raw[n]
    def schema(self, n):
        if n not in self.codec: self.codec[n] = schema_for(ROOT, "NR", n, self.version)
        return self.codec[n]
    def row(self, n, i):
        r = self[n].by_id.get(i)
        return r and self.schema(n).decode(r[2])


# donor lot 0 is a developer lot with five filled slots: a copy that only sets slot 1 would sometimes award those
EMPTY = {f"lotItem{f}0{j}": 0 for f in ("Id", "Category", "BasePoint", "Num") for j in range(2, 9)}


def build(t):
    rows, edit, lots = [], [], collections.Counter()
    def add(param, i, src, **values): rows.append({"param": param, "id": i, "copy_from": src, "from": "streams", "set": values})
    weapons = {k: json.loads((place.DATA/f"weapons/{k}.json").read_text(encoding="utf-8")) for k in IDS["weapons"]}
    absorb = t.row("EquipParamWeapon", TEMPLATE)["absorpParamId"]
    copied = ("rarity materialSetId reinforceTypeId reinforceShopCategory levelSyncCorrectId DerivationLevelType properStrength properAgility properMagic "
              "properFaith properLuck sellValue saleValue isEnhance reinforcePrice baseChangePrice").split()   # loot_weapons.weapon_rows
    for key, g in weapons.items():
        w, donor = IDS["weapons"][key], DONORS[g["weapon"]["tier"]]
        wid, base = w["weapon"], t.row("EquipParamWeapon", donor)
        add("WepAbsorpPosParam", w["absorp"], absorb, **{f"{s}Hang_{m}": -1 for s in ("left", "right") for m in range(4)})
        add("EquipParamWeapon", wid, TEMPLATE, **{k: base[k] for k in copied},
            **{k: wid if v == donor else v for k, v in base.items() if k.startswith("originEquipWep")},
            equipModelId=w["model"], iconId=w["icon"], sortId=w["sort"], absorpParamId=w["absorp"], behaviorVariationId=w["variation"], swordArtsTableId=-1, swordArtsParamId=10,  # 10 = no skill
            enableSparringGrounds=1, sparringGroundsEventFlagId=0, heroID=0, heroMovesetOverrideID=0, heroBehaviorVariationID=-1, attachEffectId=-1)
        add("EquipParamCustomWeapon", w["custom"], donor, targetWeaponId=wid, swordArtsTableId=-1, **bonus(t["EquipParamCustomWeapon"], t.schema("EquipParamCustomWeapon"), TEMPLATE, g["weapon"]["tier"]))
        add("ItemTableParam", w["leaf"], loot_merge.LEAF_ROW, itemCategory=6, itemId=wid, chanceWeight=100)
        add("ItemLotParam_map", w["lot"], 0, lotItemId01=wid, lotItemCategory01=2, lotItemBasePoint01=1000, lotItemNum01=1, getItemFlagId01=0, **EMPTY)
        add("SpEffectParam", w["trigger"], 2, effectEndurance=1.5, vfxId=-1)
        rocket = g["blast"] > 0
        for role, b in IDS["bullets"][key].items():
            nat = g["native"]
            hit = dict(atkPhysCorrection=nat["damage"], atkMagCorrection=0, atkFireCorrection=0, atkThunCorrection=0, atkDarkCorrection=0,
                       atkSuperArmorCorrection=float(nat["posture"]),
                       dmgLevel=nat["hit_level"])
            speed, reach, r = float(g["speed"]), float(g["range"]), g["radius"]
            fly = dict(atkId_Bullet=b, initVellocity=speed, maxVellocity=speed, minVellocity=speed, hitRadius=r, hitRadiusMax=r, isHitBothTeam=0)
            if role == "blast":
                donor, sfx = ROCKET_BLAST.get(key, (BLAST, 0)) if "action" in g else (BLAST, 0)
                add("Bullet", b, donor, atkId_Bullet=b, hitRadius=g["blast"]/2, hitRadiusMax=float(g["blast"]), **(STILL | dict(sfxId_Bullet=sfx) if sfx else dict(isHitBothTeam=0, HitBulletID=-1)))
                add("AtkParam_Pc", b, SHOT[2], **hit, atkAttribute=3, friendlyTarget=0, selfTarget=0)
                continue
            if rocket: fly |= dict(HitBulletID=IDS["bullets"][key]["blast"], gravityInRange=float(g["gravity"]), gravityOutRange=float(g["gravity"]), accelInRange=0., accelOutRange=0.,
                                   dist=reach, life=round(reach/speed+.05, 3), homingAngle=int(g["homing"]))
            else: fly |= dict(dist=reach, life=round(reach/speed+.05, 3), numShoot=g["pellets"], isPenetrateChr=int(g["pierce"] > 1))
            if g["pellets"] > 1: fly |= dict(shootAngleXMaxRandom=int(g["spread_aim"]), shootAngleYMaxRandom=int(g["spread_aim"]))
            judge = b % 1000
            add("BehaviorParam_PC", 100000000+w["variation"]*1000+judge, SHOT[0], variationId=w["variation"], behaviorJudgeId=judge, refType=1, refId=b, stamina=0)
            add("Bullet", b, LOB if rocket else SHOT[1], **fly)
            if rocket: hit |= dict(atkPhysCorrection=0, atkSuperArmorCorrection=0., dmgLevel=0)
            add("AtkParam_Pc", b, SHOT[2], **hit, friendlyTarget=0, selfTarget=0)
    # call-ins and strikes
    most = lambda k: 2 if k in RETIRED else STRIKES[k]["carried"]
    for n, (key, i) in enumerate(IDS["goods"].items()):
        mark, rarity = IDS["effects"][key]["use"], GOODS[key][3]
        ones = {f"vowType{k}": 1 for k in range(16)} | {f"effectTarget{x}": 1 for x in ("Self", "Friend", "Enemy", "Player", "AI", "Live", "Ghost")}
        for effect in IDS["effects"][key].values():
            add("SpEffectParam", effect, 5255, effectEndurance=.5, stateInfo=0, vfxId=-1, iconId=-1, spCategory=0, saveCategory=-1, bGameClearBonus=0, **ones)
        add("EquipParamGoods", i, 820, refId_default=mark, level2RefId=mark, level3RefId=mark, refCategory=2, goodsUseAnim=3, isConsume=1, maxNum=most(key), bagcraftMaxNum=most(key),
            useItemConferBullets=-1, itemConferBulletId=-1, level2_itemConferBulletId=-1, level3_itemConferBulletId=-1, castSfxId=-1, fireSfxId=-1, effectSfxId=-1,
            aiUseJudgeId=-1, autoReplenishType=0, iconId=IDS["goods_icons"][key], sortId=5600+n*10, rarity=rarity, sellValue=300)
        add("ItemTableParam", IDS["goods_leaves"][key], loot_merge.LEAF_ROW, itemCategory=1, itemId=i, chanceWeight=100)
        add("SpEffectParam", IDS["goods_awards"][key]["trigger"], 2, effectEndurance=1.5, vfxId=-1)
        add("ItemLotParam_map", IDS["goods_lots"][key], 0, lotItemId01=i, lotItemCategory01=1, lotItemBasePoint01=1000, lotItemNum01=1, getItemFlagId01=0, **EMPTY)
    # the safe window of dive and roll: no damage, no build-up; the DLL removes it, 0.4 s is the longest it can stay if that fails
    add("SpEffectParam", IDS["effects"]["gunner"]["safe"], 5255, effectEndurance=.4, stateInfo=0, vfxId=-1, iconId=-1, spCategory=0, saveCategory=-1, bGameClearBonus=0, **ones,
        **{f"{k}DamageCutRate": 0. for k in ("slash", "blow", "thrust", "neutral", "magic", "fire", "thunder", "dark")},
        **{f"{k}DefDamageRate": 0. for k in ("poison", "disease", "blood", "curse", "freeze", "sleep", "madness")})
    first, *rest = MIX_WEIGHTS
    add("ItemTableParam", MIX, loot_merge.LEAF_ROW, itemCategory=7, itemId=IDS["goods_leaves"][first], chanceWeight=MIX_WEIGHTS[first])
    edit.append({"param": "ItemTableParam", "id": MIX, "prepend": [dict(itemCategory=7, itemId=IDS["goods_leaves"][k], chanceWeight=MIX_WEIGHTS[k]) for k in rest]})
    # merchants: a strike takes the place of a crystal tear in 8 of the 21 stock sets, with that slot's own "sold out" flag (one to buy)
    shelf = list(STRIKES)
    offers = {i: r for i in t["ShopLineupParam"].by_id if SHOPS[0] <= i < SHOPS[-1]+1000 for r in [t.row("ShopLineupParam", i)]
              if r["equipType"] == 3 and r["sellQuantity"] == 1 and r["value"] == 5000 and 11000 <= r["equipId"] < 11100 and r["eventFlag_forStock"] > 0}
    for n, shop in enumerate(SHOPS):
        for m, flag in enumerate(STOCK_SETS):
            slot = max(i for i, r in offers.items() if shop <= i < shop+1000 and r["eventFlag_forRelease"] == flag); key = shelf[(m+3*n) % len(shelf)]
            edit.append({"param": "ShopLineupParam", "id": slot, "set": dict(equipId=IDS["goods"][key], value=PRICE[STRIKES[key]["rarity"]], sellQuantity=1, setNum=1)}); lots["strikes in shops"] += 1
        left = collections.Counter(r["equipId"] for i, r in offers.items() if shop <= i < shop+1000 and i not in {e["id"] for e in edit if e["param"] == "ShopLineupParam"})
        assert {r["equipId"] for i, r in offers.items() if shop <= i < shop+1000} == set(left), "a tear would leave a shop"
    # weapons: the general pools of their tier, with the weight every other added weapon has there
    # --guns-only: no imported weapons there; loot_imports.py alone then puts the guns into the general tables
    doc = {"rows": [], "edit": []} if GUNS_ONLY else json.loads((ROOT/"extracted/streams/weapons/rows.json").read_text(encoding="utf-8"))
    tier = {r["id"]: r["set"]["rarity"] for r in doc["rows"] if r["param"] == "EquipParamWeapon"}
    leaf = {r["id"]: tier[r["set"]["itemId"]] for r in doc["rows"] if r["param"] == "ItemTableParam"}
    for e in doc["edit"]:
        if "prepend" not in e: continue
        f = e["prepend"][0]
        new = [dict(itemCategory=7, itemId=IDS["weapons"][k]["leaf"], chanceWeight=f["chanceWeight"]) for k, g in weapons.items() if g["weapon"]["tier"] == leaf[f["itemId"]]]
        if new: edit.append({"param": "ItemTableParam", "id": e["id"], "prepend": new}); lots["weapon pools"] += 1
    # call-ins: a free slot of lots that only chests / only strong enemies use, where the draw is random
    busy = {(e["param"], e["id"]) for f in (ROOT/"extracted/streams").glob("*/rows.json") for e in json.loads(f.read_text(encoding="utf-8-sig")).get("edit", [])}
    chance = collections.defaultdict(list)
    for source, param in (("chest", "ItemLotParam_map"), ("strong_enemy", "ItemLotParam_enemy"), ("strong_map", "ItemLotParam_map")):
        for i, placed in ((int(a), b) for a, b in SOURCES[source].items()):
            r = t.row(param, i)
            points = r and [r[f"lotItemBasePoint0{j}"] for j in range(1, 9)]
            free = [j for j in range(1, 9) if r and not r[f"lotItemCategory0{j}"] and not r[f"lotItemBasePoint0{j}"] and not r[f"lotItemId0{j}"]]
            kinds = [r[f"lotItemCategory0{j}"] for j in range(1, 9) if points[j-1]] if r else []
            # nothing / goods / table side by side is a native mix; a lot that always gives the same thing keeps doing so
            ok = r and free and set(kinds) <= {0, 1, 7} and set(kinds) != {0} and (len(kinds) > 1 or kinds == [7]) and (param, i) not in busy
            if not ok: lots[f"{source} lots left alone"] += 1; chance[source] += [(0, placed)]; continue
            p, j = max(1, round(sum(points)*CALLIN_SHARE/(1-CALLIN_SHARE))), free[0]
            edit.append({"param": param, "id": i, "set": {f"lotItemId0{j}": MIX, f"lotItemCategory0{j}": 7, f"lotItemBasePoint0{j}": p, f"lotItemNum0{j}": 1}})
            busy.add((param, i)); lots[f"{source} lots"] += 1; chance[source] += [(p/(sum(points)+p), placed)]
    rate = {k: round(sum(a*b for a, b in x)/max(1, sum(b for _, b in x)), 4) for k, x in chance.items()}
    names = {"WeaponName": {str(g["weapon"]["id"]): g["name"] for g in weapons.values()}, "WeaponCaption": {str(g["weapon"]["id"]): g["weapon"]["caption"] for g in weapons.values()},
             "GoodsName": {str(IDS["goods"][k]): x[0] for k, x in GOODS.items()}, "GoodsInfo": {str(IDS["goods"][k]): x[1] for k, x in GOODS.items()},
             "GoodsCaption": {str(IDS["goods"][k]): x[2] for k, x in GOODS.items()}}
    return {"rows": rows, "edit": edit, "drop": []}, names, dict(lots), rate


LINKS = {"EquipParamWeapon": {"absorpParamId": "WepAbsorpPosParam", "reinforceTypeId": "ReinforceParamWeapon", "attackElementCorrectId": "AttackElementCorrectParam",
                              "residentSpEffectId": "SpEffectParam", "residentSpEffectId1": "SpEffectParam", "residentSpEffectId2": "SpEffectParam"},
         "EquipParamCustomWeapon": {"targetWeaponId": "EquipParamWeapon", **{f"attachEffectTableId_{n}": "AttachEffectTableParam" for n in range(1, 7)}}, "Bullet": {"atkId_Bullet": "AtkParam_Pc", "HitBulletID": "Bullet", "intervalCreateBulletId": "Bullet"},
         "EquipParamGoods": {"refId_default": "SpEffectParam", "level2RefId": "SpEffectParam", "level3RefId": "SpEffectParam"},
         "AtkParam_Pc": {f"spEffectId{i}": "SpEffectParam" for i in range(5)}, "SpEffectParam": {"replaceSpEffectId": "SpEffectParam", "cycleOccurrenceSpEffectId": "SpEffectParam"}}
CATEGORY = {1: "EquipParamGoods", 2: "EquipParamWeapon", 6: "EquipParamCustomWeapon", 7: "ItemTableParam"}


def check(t, doc, names):
    bad, n = [], collections.Counter()
    touched = {r["param"] for r in doc["rows"]+doc["edit"]}
    before = {p: [(r[0], r[2]) for r in t[p].rows] for p in touched}
    def same(a, b): return a == b or (isinstance(b, float) and abs(a-b) <= 1e-5*max(1, abs(b)))
    for r in doc["rows"]:                                    # exactly regulation.py's rows loop
        p, i, s = r["param"], r["id"], t.schema(r["param"])
        if i in t[p].by_id: bad.append((p, i, "exists")); continue
        src = t[p].by_id[r["copy_from"]]; unknown = set(r["set"])-set(s.decode(src[2]))
        if unknown: bad.append((p, i, "unknown fields", sorted(unknown))); continue
        body = s.encode(r["set"], src[2]); back = s.decode(body)
        if any(not same(back[k], v) for k, v in r["set"].items()): bad.append((p, i, "value lost", {k: (v, back[k]) for k, v in r["set"].items() if not same(back[k], v)}))
        new = [i, src[1], body, src[3]]; t[p].rows.append(new); t[p].by_id[i] = new; n["rows"] += 1; n["fields"] += len(r["set"])
    for r in doc["edit"]:
        if "prepend" in r: n["table entries"] += loot_merge.prepend(t.raw, t.schema, r); continue
        row, s = t[r["param"]].by_id[r["id"]], t.schema(r["param"]); old = s.decode(row[2]); row[2] = s.encode(r["set"], row[2]); back = s.decode(row[2])
        if any(back[k] != {**old, **r["set"]}[k] for k in back): bad.append((r["param"], r["id"], "edit"))
        n["lot edits"] += 1
    for p in touched:
        again = R.Raw(t[p].pack())
        if [(r[0], r[2]) for r in again.rows] != [(r[0], r[2]) for r in sorted(t[p].rows, key=lambda r: r[0])]: bad.append((p, "pack"))
        edited = {r["id"] for r in doc["edit"] if r["param"] == p}; own = {r["id"] for r in doc["rows"] if r["param"] == p}
        if sorted(x for x in before[p] if x[0] not in edited) != sorted((r[0], r[2]) for r in again.rows if r[0] not in edited and r[0] not in own): bad.append((p, "a the base build row changed"))
        n["tables packed and read back"] += 1
    def follow(p, i, field, v, target):
        n["links"] += 1
        if v not in t[target].by_id: bad.append((p, i, field, v, "missing in "+target))
    for r in doc["rows"]:
        p, i, row = r["param"], r["id"], t.row(r["param"], r["id"])
        for f, target in LINKS.get(p, {}).items():
            if row[f] > 0: follow(p, i, f, row[f], target)
        if p == "BehaviorParam_PC": follow(p, i, "refId", row["refId"], "Bullet")
        if p in ("Bullet", "AtkParam_Pc") and any(row.get(f) for f in ("isHitBothTeam", "friendlyTarget", "selfTarget")): bad.append((p, i, "could hurt players"))
        if p == "EquipParamWeapon":
            for u in range(4-row["rarity"]): follow(p, i, "reinforce level", row["reinforceTypeId"]+u, "ReinforceParamWeapon")
        if p == "EquipParamGoods":
            if row["isConsume"] != 1 or row["maxNum"] not in (1, 2) or row["refCategory"] != 2: bad.append((p, i, "goods"))
        for a, b in [("itemCategory", "itemId")]*(p == "ItemTableParam")+[(f"lotItemCategory0{j}", f"lotItemId0{j}") for j in range(1, 9)]*p.startswith("ItemLot"):
            if row[a]: follow(p, i, b, row[b], CATEGORY[row[a]])
    # loot: every gun and call-in can be reached from a lot that players meet
    s, table = t.schema("ItemTableParam"), collections.defaultdict(list)
    for r in t["ItemTableParam"].rows: table[r[0]].append(s.decode(r[2]))
    found, seen, own = set(), set(), {r["id"] for r in doc["rows"] if r["param"].startswith("ItemLot")}
    todo = [t.row(p, i)[f"lotItemId0{j}"] for p in ("ItemLotParam_map", "ItemLotParam_enemy") for i in t[p].by_id if i not in own for j in range(1, 9)
            if t.row(p, i)[f"lotItemCategory0{j}"] == 7 and t.row(p, i)[f"lotItemBasePoint0{j}"] > 0] if doc["edit"] else []
    while todo:
        k = todo.pop()
        if k in seen: continue
        seen.add(k)
        for e in table[k]:
            if e["chanceWeight"] > 0: todo.append(e["itemId"]) if e["itemCategory"] == 7 else found.add((e["itemCategory"], e["itemId"]))
    lost = ({(6, w["custom"]) for w in IDS["weapons"].values()} | {(1, IDS["goods"][k]) for k in STRIKES})-found
    if GUNS_ONLY: lost = {x for x in lost if x[0] != 6}
    if lost: bad.append(("loot never reaches", sorted(lost)))
    if old := {(1, IDS["goods"][k]) for k in RETIRED} & found: bad.append(("retired call-ins still drop", sorted(old)))
    from chr_shared import MSG, texts
    have = texts(R.DB/MSG)
    for f, x in names.items():
        for i, text in x.items():
            n["texts"] += 1
            if f not in have or have[f].get(int(i)) or not text.strip() or not text.isascii(): bad.append((f, i, "text"))
    return bad, dict(n)


def main():
    t = Tables(); doc, names, lots, rate = build(t)
    own = place.DATA/"nightwatch_strike_rows.json"                 # the strikes' native bullets
    if not own.exists(): raise SystemExit(f"{own} is missing: run tools/nightwatch/strikes/make_native.py --data {place.DATA.name} first")
    doc["rows"] += json.loads(own.read_text(encoding="utf-8"))["rows"]
    bad, n = check(t, doc, names)
    print("rows", dict(collections.Counter(r["param"] for r in doc["rows"]))); print("checked", n); print("loot", lots, "mean call-in chance per placement", rate)
    if bad:
        for b in bad[:30]: print("PROBLEM", b)
        raise SystemExit(f"{len(bad)} problems: nothing written")
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT/"rows.json").write_text(json.dumps(doc, indent=0)+"\n", encoding="utf-8"); (OUT/"names.json").write_text(json.dumps(names, indent=1)+"\n", encoding="utf-8")
    (OUT/"REPORT.json").write_text(json.dumps(dict(checked=n, loot=lots, chance=rate), indent=1)+"\n", encoding="utf-8"); print("ALL OK ->", OUT)


if __name__ == "__main__":
    main()
