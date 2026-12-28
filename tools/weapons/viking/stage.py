"""The five Valheim weapons: own swings (moves.py), rows, texts, icons, part files -> added to the block weapons' stream (extracted/block/data), which the addon build reads.

    tools/.venv/Scripts/python.exe tools/weapons/viking/stage.py     (after models.py --export, items.py, parts.py --parts and motions.py --hkx)
tools/weapons/block/stage.py writes that stream anew and calls this script at its end; alone it may be repeated, it replaces only its own ids.
VK_STREAM=<folder>: works in that copy of a stream (its chr folder) and writes the rows to <folder>_work, nothing else (offline tests).
The data files are called data/weapons/mc_vh_*.json: the icon, award-event and Boss Lab lists read mc_*.json. "origin" says where a weapon is from."""
import json, os, shutil, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[3]; sys.path[:0] = [str(ROOT/"tools/streams"), str(ROOT/"tools/weapons"), str(ROOT/"tools/weapons/viking")]
import moves
SCRATCH = os.environ.get("VK_STREAM"); SRC, DATA, FILES = ROOT/"extracted/viking", ROOT/"extracted/block/data", Path(SCRATCH) if SCRATCH else ROOT/"extracted/streams/weapons/files"
FIRST = 19      # numbering of block/stage.py's ids(): 0-18 are its own ITEMS, 19-23 are these (reserved)
FROST = 107600  # native frostbite build-up (38), as on the Dark Moon Greatsword
KEEP = "rarity materialSetId reinforceTypeId reinforceShopCategory levelSyncCorrectId sellValue saleValue reinforcePrice baseChangePrice".split()
# native = weapon of the model whose points we use (moves, trails); tier = native of the same class with the rarity; attack against natives of that class and rarity
ITEMS = [   # the order fixes the ids: only append
    dict(key="mc_vh_stagbreaker", name="Stagbreaker", model=9191, native=12010000, tier=12000000, rarity=0, attack=88, skill=506, set={},
         caption="A heavy log of a hammer, bound with antlers.\nEvery blow is one slow slam that hits all around the point of impact.\nSkill: Ground Slam. Leap up and bring the whole weight down on everything around you."),
    dict(key="mc_vh_atgeir_blackmetal", name="Black Metal Atgeir", model=9194, native=18000000, tier=18150000, rarity=1, attack=78, skill=103, set={},
         caption="A long polearm with a broad blade of dark metal.\nThree stabs, the last one the hardest. The strong attack whirls it in a full circle.\nSkill: Spinning Slash. Whirl the blade in a full circle to keep a crowd at bay."),
    dict(key="mc_vh_frostner", name="Frostner", model=9192, native=11080000, tier=11120000, rarity=2, attack=68, skill=501, set=dict(spEffectBehaviorId1=FROST, spAttribute=23, attackBaseDark=22),
         caption="A silver hammer that is always cold to the touch. Its blows build up frostbite\nand carry holy damage. Third blow and strong attack throw enemies back.\nSkill: Hoarfrost Stomp. Stamp a trail of ice across the ground."),
    dict(key="mc_vh_draugr_fang", name="Draugr Fang", model=9195, native=41040000, tier=41040000, rarity=2, attack=70, skill=402, set={},
         caption="A bow of bone and sinew. Its arrows build up poison.\nSkill: Mighty Shot. Draw further than the bow should bear and let go."),
    dict(key="mc_vh_mistwalker", name="Mistwalker", model=9193, native=2000000, tier=2140000, rarity=3, attack=118, skill=101, set=dict(spEffectBehaviorId1=FROST, spAttribute=23, residentSpEffectId=moves.GLOW),
         caption="A pale sword that glimmers like fog at dawn. Its cuts build up frostbite.\nThe third cut is the hardest. The strong attack is a lunging thrust.\nSkill: Impaling Thrust. Put your whole body behind one piercing stab.")]


def ids(n): return dict(id=92710000+n*10000, icon=29181+n, trigger=66990771+n, award_event=9990771+n, leaf=460000220+n)


def rows():
    import loot_merge, regulation as R
    from param_codec import schema_for
    sys.path.insert(0, str(ROOT/"tools/weapons")); from bonus import bonus
    data, version = R.tables(R.DB); codec = schema_for(ROOT, "NR", "EquipParamWeapon", version); custom, custom_codec = R.Raw(data["EquipParamCustomWeapon"]), schema_for(ROOT, "NR", "EquipParamCustomWeapon", version); wep = R.Raw(data["EquipParamWeapon"]); out = []
    get = lambda i: codec.decode(wep.by_id[i][2]); arts = R.Raw(data["SwordArtsParam"]).by_id; effects = R.Raw(data["SpEffectParam"]).by_id
    empty = {f"lotItem{f}0{j}": 0 for f in ("Id", "Category", "BasePoint", "Num") for j in range(2, 9)}
    def add(param, i, src, **v): out.append({"param": param, "id": i, "copy_from": src, "from": "streams", "set": v})
    # own swings: hits, the cold burst on a hit body (sfx of the native frost bolts' hit) and the glow of Mistwalker (the look of a frost grease, without its effects)
    def table(p): c = schema_for(ROOT, "NR", p, version); return {i: c.decode(x[2]) for i, x in R.Raw(data[p]).by_id.items()}
    vfx = R.Raw(data["SpEffectVfxParam"]).by_id
    assert not {moves.BURST, moves.GLOW} & (set(effects) | set(vfx)); moves.hit_rows(add, table("AtkParam_Pc"), table("BehaviorParam_PC")); plain = {f"{t}AttackRate": 1. for t in ("physics", "magic", "fire", "thunder", "dark")} | {f"{t}DamageCutRate": 1. for t in ("slash", "blow", "thrust", "neutral", "magic", "fire", "thunder", "dark")}
    add("SpEffectVfxParam", moves.BURST, 260, midstSfxId=-1, midstDmyId=-1, initSfxId=5032002, initDmyId=905, footEffectOffset=0, wetAspectType=0); add("SpEffectParam", moves.BURST, 125, **plain, effectEndurance=.4, spCategory=0, vfxId=moves.BURST)
    add("SpEffectVfxParam", moves.GLOW, 5092); add("SpEffectParam", moves.GLOW, 826, effectEndurance=-1., iconId=-1, atkOccurrenceSpEffectId=-1, spCategory=0, freezeAttackPower=0, arrowBehaviorOffset=0, spEffectTextId_1=-1, spAttribute=254, vfxId=moves.GLOW)
    for n, w in enumerate(ITEMS, FIRST):
        d, src = ids(n), w["native"]; base, tier = get(src), get(w["tier"]); assert tier["rarity"] == w["rarity"] and tier["wepmotionCategory"] == base["wepmotionCategory"], w["key"]
        assert w["skill"] in arts and w["set"].get("spEffectBehaviorId1", FROST) in effects, w["key"]
        own = {}
        if w["key"] in moves.KEYS: cls, sec, _, var = moves.SETS[moves.KEYS[w["key"]]]; assert base["wepmotionCategory"] == cls, w["key"]; own = dict(spAtkcategory=sec, behaviorVariationId=var, heroID=0, heroMovesetOverrideID=0, heroBehaviorVariationID=-1)   # else a character with an own moveset for the class (Guardian: halberds) never plays ours
        origin = {k: d["id"] if v == src else v for k, v in base.items() if k.startswith("originEquipWep")}
        add("EquipParamWeapon", d["id"], src, **{k: tier[k] for k in KEEP}, **origin, **w["set"], **own, attackBasePhysics=w["attack"], equipModelId=w["model"], iconId=d["icon"],
            sortId=d["id"], swordArtsTableId=-1, swordArtsParamId=w["skill"], attachEffectId=-1, enableSparringGrounds=1, sparringGroundsEventFlagId=0)
        add("EquipParamCustomWeapon", d["id"], src, targetWeaponId=d["id"], swordArtsTableId=-1, **bonus(custom, custom_codec, src, w["rarity"]))
        add("ItemTableParam", d["leaf"], loot_merge.LEAF_ROW, itemCategory=6, itemId=d["id"], chanceWeight=100)
        add("ItemLotParam_map", d["id"], 0, lotItemId01=d["id"], lotItemCategory01=2, lotItemBasePoint01=1000, lotItemNum01=1, getItemFlagId01=0, **empty)
        add("SpEffectParam", d["trigger"], 2, effectEndurance=1.5, vfxId=-1)
        if not SCRATCH: (ROOT/f"data/weapons/{w['key']}.json").write_text(json.dumps({"comment": "Written by tools/weapons/viking/stage.py", "origin": "Valheim", "runner": "native", "key": w["key"],
            "weapon": {**d, "model": w["model"], "name": w["name"], "caption": w["caption"], "tier": w["rarity"]}}, indent=1)+"\n", encoding="utf-8")
    return out


def merge(new):
    if SCRATCH: Path(SCRATCH+"_work").mkdir(exist_ok=True); (Path(SCRATCH+"_work")/"rows.json").write_text(json.dumps(new, indent=1)); return
    f, t = DATA/"rows.json", DATA/"names.json"; doc, names = (json.loads(x.read_text(encoding="utf-8")) for x in (f, t)); mine = {(r["param"], r["id"]) for r in new}
    doc["rows"] = [r for r in doc["rows"] if (r["param"], r["id"]) not in mine]+new
    keys = [(r["param"], r["id"]) for r in doc["rows"]]; assert len(set(keys)) == len(keys), "duplicate ids in the stream"
    others = [json.loads(p.read_text(encoding="utf-8"))["weapon"] for p in (ROOT/"data/weapons").glob("*.json") if not p.name.startswith("mc_vh_") and p.name.startswith(("mc_", "nw_"))]
    for n, w in enumerate(ITEMS, FIRST):
        d = ids(n); assert not any(o.get(k) == d[k] for o in others for k in d), ("id used by another weapon", w["key"])
        names["WeaponName"][str(d["id"])], names["WeaponCaption"][str(d["id"])] = w["name"], w["caption"]
    for p, x in ((f, doc), (t, names)): q = p.with_suffix(".tmp"); q.write_text(json.dumps(x, indent=1), encoding="utf-8"); q.replace(p)
    print(len(new), "Valheim rows,", len(doc["rows"]), "in the stream")


def icons():
    """the item's own inventory picture, same file names as the block weapons'"""
    from PIL import Image
    import weapon_mhw
    dest = DATA/"icons/menu"; dest.mkdir(parents=True, exist_ok=True)
    for n, w in enumerate(ITEMS, FIRST):
        img = Image.open(SRC/f"icons/{w['key'][3:]}.png").convert("RGBA")
        for kind, px in (("hi", 1024), ("low", 512), ("atlas", 160)):
            f = dest/f"mhw_icon_{ids(n)['icon']}_{kind}.dds"; inner = px*13//16//16*16; card = Image.new("RGBA", (px, px)); card.paste(img.resize((inner, inner), Image.LANCZOS), ((px-inner)//2,)*2)
            if kind == "atlas": card.save(f.with_suffix(".png"))
            if not f.exists(): weapon_mhw.bc7_dds(card, f, mips=False)


def main():
    parts = [SRC/f"models/wp_a_{w['model']}{s}.partsbnd.dcx" for w in ITEMS for s in ("", "_l")]; missing = [p.name for p in parts if not p.exists()]; assert not missing, f"run parts.py --parts: {missing}"
    moves.install(FILES, Path(SCRATCH+"_work") if SCRATCH else SRC/"stage_work"); merge(rows())
    if SCRATCH: return
    icons()
    for p in parts: shutil.copy2(p, FILES/"parts"/p.name)
    (ROOT/"data/weapons/viking_ids.json").write_text(json.dumps({"comment": "Written by tools/weapons/viking/stage.py; id = EquipParamWeapon, EquipParamCustomWeapon and ItemLotParam_map; leaf = ItemTableParam",
        "weapons": [dict(key=w["key"], name=w["name"], rarity=w["rarity"], model=w["model"], **ids(n)) for n, w in enumerate(ITEMS, FIRST)]}, indent=1)+"\n", encoding="utf-8")
    print(len(parts), "Valheim part files")


if __name__ == "__main__": main()
