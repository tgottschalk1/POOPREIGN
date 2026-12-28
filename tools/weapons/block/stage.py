"""Minecraft swords: weapon class 64, rows, texts, data files -> the addon's weapon stream (docs/BLOCK_AND_VIKING_WEAPONS.md).

    tools/.venv/Scripts/python.exe tools/weapons/block/stage.py      (after models.py --parts and motions.py --hkx)
Runs tools/nightwatch/stage.py first: that one restores clean copies and applies the guns, so this may be repeated.
MC_STREAM=<folder>: works in that copy of a stream the guns are already in, without the guns' and the Valheim step (offline tests)."""
import json, os, shutil, subprocess, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[3]; sys.path[:0] = [str(ROOT/"tools/streams"), str(ROOT/"tools/weapons/block"), str(ROOT/"tools/weapons")]
SCRATCH = os.environ.get("MC_STREAM"); FILES, OUT = Path(SCRATCH) if SCRATCH else ROOT/"extracted/streams/weapons/files", ROOT/"extracted/block"; WORK = Path(SCRATCH+"_work") if SCRATCH else OUT/"stage_work"
TOOL, COPY = ROOT/"tools/NrTool/bin/out/NrTool.exe", ROOT/"tools/NrTool/bin/next/NrTool.exe"
CLASS, BASE, TAE, GRAPH = 64, 23, 5000000, 7000500
ANI, BEH, HI = FILES/"chr/c0000.anibnd.dcx", FILES/"chr/c0000.behbnd.dcx", FILES/"chr/c0000_a00_hi.anibnd.dcx"
SWING, RUN, AIR, LAND, SWEEP = 861010, 861011, 861012, 861013, 861040
HIT = (.10, .22)                        # the blade passes in every sword clip of ours (motions.py)
# own behaviour sets: a copy of the straight sword's (variation 200) whose hits all count the same and push a little; a sprinting hit pushes
# harder, Netherite a little harder still. variation: (push, push of a sprinting hit) in the units of AtkParam knockbackDist, native 0.9
SETS = {5246: (.9, 1.8), 5247: (1.2, 2.2)}
# attack strength (Minecraft 0.2 + 0.8 * s * s) as attack-rate rows; the DLL puts the nearest one on the player for one swing. 1.5 = critical hit
STRENGTH, AWAY = {66990820+i: f for i, f in enumerate((.30, .45, .60, .75, .88, 1.5))}, 66990830
POINTS = {"mc_sword_wood": 4, "mc_sword_stone": 5, "mc_sword_copper": 5, "mc_sword_iron": 6, "mc_sword_gold": 4, "mc_sword_diamond": 7, "mc_sword_netherite": 8}      # Minecraft damage: a sweep does 1 of these
# key: name, rarity, attack (Minecraft 4 / 5 / 5 / 6 / 4 / 7 / 8 on the scale of native straight swords of that rarity)
SWORDS = {"mc_sword_wood": ("Wooden Sword", 0, 62), "mc_sword_stone": ("Stone Sword", 0, 70), "mc_sword_copper": ("Copper Sword", 1, 80),
          "mc_sword_iron": ("Iron Sword", 1, 88), "mc_sword_gold": ("Golden Sword", 0, 62), "mc_sword_diamond": ("Diamond Sword", 2, 107),
          "mc_sword_netherite": ("Netherite Sword", 3, 118)}
DONOR = (2000000, 2040000, 2060000, 2140000)
# Minecraft's full shot does 9 / 10.5 / 12 / 15 with Power I / II / III / V: the same climb, on the scale of native light bows
BOWS = {"mc_bow_power1": ("Bow (Power I)", 0, 50), "mc_bow_power2": ("Bow (Power II)", 1, 59), "mc_bow_power3": ("Bow (Power III)", 2, 70), "mc_bow_power5": ("Bow (Power V)", 3, 88)}
BOW_CAPTION = "A simple bow of wood and string from another world.\nDraw it for a full second for its strongest shot. Power makes its arrows hit harder."
# (name, rarity, attack, bullets shot, goes through bodies, reload speed); attack on the scale of native crossbows of that rarity
CROSSBOWS = {"mc_crossbow_quick1": ("Crossbow (Quick Charge I)", 0, 108, 1, 0, 1.25), "mc_crossbow_pierce2": ("Crossbow (Piercing II)", 1, 138, 1, 1, 1.),
             "mc_crossbow_multi": ("Crossbow (Multishot)", 2, 90, 3, 0, 1.), "mc_crossbow_quick3": ("Crossbow (Quick Charge III, Piercing IV)", 3, 144, 1, 1, 2.5)}
CROSSBOW_CAPTION = {1: "A crossbow from another world that stays loaded until you shoot.\nQuick Charge: it loads faster.", 2: "A crossbow from another world that stays loaded until you shoot.\nPiercing: its bolts fly on through the enemies they hit.",
                    3: "A crossbow from another world that stays loaded until you shoot.\nMultishot: it shoots three bolts at once, in a fan.", 4: "A crossbow from another world that stays loaded until you shoot.\nIt loads much faster, and its bolts fly on through the enemies they hit."}
# (name, rarity, attack, damage of the throw, Loyalty): Loyalty III on all, Impaling I / II / III / V is what rises. The keys are older than that and
# stay (saves, data files). The throw's damage grows with the player's level like the guns' (src/lab/gunner.cpp, trident.hpp)
TRIDENTS = {"mc_trident_loyalty1": ("Trident (Loyalty III, Impaling I)", 0, 74, 220, 3), "mc_trident_loyalty2": ("Trident (Loyalty III, Impaling II)", 1, 90, 270, 3),
            "mc_trident_loyalty3": ("Trident (Loyalty III, Impaling III)", 2, 108, 330, 3), "mc_trident_impaling5": ("Trident (Loyalty III, Impaling V)", 3, 130, 370, 3)}
# throw = HP at level 15 without upgrades, thrown again and again from 8 m about as much per second as a native spear's stabs. THROW_UP: by upgrade and
# rarity, as native weapons grow (tools/streams/weapon_balance.py)
THROW_UP = ((1, 1.23, 1.5, 1.7), (1, 1.21, 1.37), (1, 1.14), (1,))
TRIDENT_CAPTION = "A three-pronged spear of the deep from another world.\nThe strong attack or the skill button throws it.\nLoyalty: it flies back to your hand. Impaling: stabs and throws hit harder."
TRIDENT_CLASS, SPEAR, THROW_HOLD, THROW, THROW_AIR = 65, 36, 861050, 861060, 861062
CAST = {861050: .80, 861060: .34, 861062: .30}                    # when it leaves the hand, in our clips (motions.py)
def throws():
    """every strong attack of the class: {animation: (clip, animation its events come from)}"""
    out = {}
    for h in (0, 2000):
        for a in (30500, 30510, 30600, 30610, 30620, 30630): out[a+h] = (THROW_HOLD, 30500+h)
        for a in (30505, 30515, 30605, 30615, 30625, 30635, 30210, 30700): out[a+h] = (THROW, 30505+h)
        for a in (31230, 31240, 31250): out[a+h] = (THROW_AIR, a+h)
        out[31270+h] = (THROW, 31270+h)       # landed before it left the hand
    return out
RELEASE = {a: CAST[c] for a, (c, _) in throws().items()}
EVENTS = {861091: "AttackRightHeavy1End", 861092: "AttackBothHeavy1End"}      # W_Event<id>: the DLL starts a throw with it, one / both hands
LISTS = (("action/eventnameid.txt", "W_Event"),)
BOW_MODEL, CROSSBOW_MODEL, TRIDENT_MODEL = 9181, 9182, 9183
BOLT, VARIATION = 20200000, 5200        # native bolt bullet; behaviour rows 100000000 + variation * 1000 + judge (300, 400 = shots)
ITEMS = [(k, *v, "sword") for k, v in SWORDS.items()]+[(k, *v, "bow") for k, v in BOWS.items()]+[(k, *v[:3], "crossbow") for k, v in CROSSBOWS.items()]+[(k, *v[:3], "trident") for k, v in TRIDENTS.items()]     # the order fixes the ids: only append
CAPTION = "A blocky sword from another world.\nEvery attack is one quick chop. It needs a short pause to hit at full strength;\nthen it sweeps those beside the target, or lands a critical hit while you fall."


def ids(n): return dict(id=92710000+n*10000, model=9171+n if n < 7 else BOW_MODEL if n < 11 else CROSSBOW_MODEL if n < 15 else TRIDENT_MODEL, icon=29181+n, trigger=66990771+n, award_event=9990771+n, leaf=460000220+n)


def text(kind, key=""):
    if kind == "trident": return TRIDENT_CAPTION
    if kind == "crossbow": return CROSSBOW_CAPTION[list(CROSSBOWS).index(key)+1]
    return CAPTION if kind == "sword" else BOW_CAPTION


def tool(exe, *a):
    r = subprocess.run([str(exe), *map(str, a)], capture_output=True, text=True, encoding="utf-8", errors="replace")
    if r.returncode: raise SystemExit(f"{a[0]} failed: {(r.stdout+r.stderr)[-600:]}")
    return r.stdout.strip()


def events(cls): return {x["id"]: x["events"] for x in json.loads((OUT/f"work/a{cls}.json").read_text(encoding="utf-8"))}
def jump(E, table, after=0.): return min(e["start"] for e in E if e["type"] == 0 and e["params"]["Jump Table ID"].split("(")[0] == str(table) and e["start"] > after)
def hits(E): return [(e["start"], e["end"]) for e in E if e["type"] == 1]


def sword_spec():
    """warp = [native time, time in our clip]. Every attack is one of our chops; the next one may start .34 s after the last"""
    E, spec = events(BASE), {}
    def ground(anim, src, clip, judge, end=1.4):
        (h0, h1), = hits(E[src]); a, m = jump(E[src], 4, h1), jump(E[src], 11, h1); m = max(m, a+.05)
        spec[anim] = dict(clip=clip, events_from=src, judge=judge, warp=[[0, 0], [round(h0-.1, 4), .04], [round(h0, 4), HIT[0]], [round(h1, 4), HIT[1]], [round(a, 4), .34], [round(m, 4), .44], [round(m+1.2, 4), end]])
    for h, j in ((0, 0), (2000, 200)):
        for a in (30000, 30010, 30020, 30030, 30040, 30300, 30400): ground(a+h, 30000+h, SWING, j)
        for a in (30200, 30210): ground(a+h, 30200+h, RUN, j+120)
        for a in (30500, 30505, 30510, 30515, 30600, 30605, 30610, 30615, 30620, 30625, 30630, 30635, 30700): ground(a+h, 30000+h, SWEEP, j, 1.5)
        for a in (30080, 30081, 30090, 30091, 30501, 30601, 30621):        # the lead-in of a second attack: gone at once
            spec[a+h] = dict(clip=SWING, events_from=30081+h, warp=[[0, .02], [.4, .07]])
        for a in (31030, 31040, 31050, 31230, 31240, 31250):
            (h0, h1), = hits(E[31030+h]); spec[a+h] = dict(clip=AIR, events_from=31030+h, judge=j, warp=[[0, 0], [round(h0-.1, 4), .04], [round(h0, 4), HIT[0]], [round(h1, 4), HIT[1]], [1.0, 1.0]])
        spec[31260+h] = dict(clip=BASE*1000000+31060+h, events_from=31060+h)      # falling on after it: no blade
        for a in (31070, 31270): ground(a+h, 31070+h, SWING, j)
        for a in (31071, 31072, 31081, 31082, 31271, 31272, 31281, 31282): spec[a+h] = dict(clip=LAND, events_from=a+h)
    for a in (30550, 30555, 30560, 30565, 30705): ground(a, 30000, SWEEP, 0, 1.5)
    return {str(k): v for k, v in spec.items() if k in E}


def trident_spec():
    """the native spear, its strong attacks replaced by the throw (no blade hit; the DLL flies it; not drawn in the hand while away)"""
    E, spec = events(SPEAR), {}
    for anim, (clip, src) in throws().items():
        if anim not in E: continue
        rel = CAST[clip]; (h0, h1), *_ = hits(E[src]); s = spec[str(anim)] = dict(clip=clip, events_from=src, drop=[1], hide=[rel, rel+1.3])
        if clip == THROW_AIR: s["warp"] = [[0, 0], [round(h0, 4), rel], [round(h1, 4), .7], [1.0, 1.0]] if h1 < 1 else [[0, 0], [round(h0, 4), rel], [round(h1, 4), round(h1, 4)]]; s["hide"] = [rel, 1.]; continue
        a, m = jump(E[src], 4, h1), jump(E[src], 11, h1); a, m = min(a, m-.05), max(m, a+.05); lead = [[0, 0], [round(h0, 4), rel]]
        if clip == THROW_HOLD:                                        # letting go counts from .12 s on (SpEffect 100280): a tap throws after .46 s, holding after .80 s
            c0, c1 = next((e["start"], e["end"]) for e in E[src] if e["type"] == 67 and "100280" in str(e["params"]))
            lead = [[0, 0], [round(c0, 4), .12], [round(min(c1, h0-.05), 4), .72], [round(h0, 4), rel]]
        s["warp"] = lead+[[round(h1, 4), rel+.06], [round(a, 4), rel+.60], [round(m, 4), rel+.70], [round(m+1.2, 4), rel+1.48]]
    for h in (0, 2000):
        spec[str(31260+h)] = dict(clip=SPEAR*1000000+31260+h, events_from=31260+h, drop=[1])
    return spec


def names():
    """the DLL's own way into the throw: event names for two native states (graph-event-alias) and their line in the engine's list"""
    import re
    tool(TOOL, "binder-get", BEH, GRAPH, WORK/"alias0.hkx"); n = 0
    for n, (i, state) in enumerate(EVENTS.items(), 1): print(tool(COPY, "graph-event-alias", WORK/f"alias{n-1}.hkx", state, i, WORK/f"alias{n}.hkx"))
    tool(TOOL, "binder-replace", BEH, GRAPH, WORK/f"alias{n}.hkx")
    for f, prefix in LISTS:
        data = (FILES/f).read_bytes().rstrip(b"\0"); got = re.findall(rb'(?m)^(\d+)\s*=\s*"([^"]*)"', data); num = max(int(i) for i, _ in got); lines = []
        for i in EVENTS:
            name = f"{prefix}{i}".encode(); assert name not in {x for _, x in got}, name
            num += 1; lines.append(b'%-4d = "%s"\r\n' % (num, name))
        data = re.sub(rb"(?m)^Num(\s*)= \d+", lambda m: b"Num"+m[1]+b"= %d" % num, data, count=1).rstrip(b"\r\n")+b"\r\n"+b"".join(lines)
        t = (FILES/f).with_name("mc_names.tmp"); t.write_bytes(data+b"\0"*(-len(data) % 16)); os.replace(t, FILES/f)      # a new file: the old one may be a hard link


def moveset():
    WORK.mkdir(parents=True, exist_ok=True)
    (WORK/"spec.json").write_text(json.dumps(sword_spec()))
    tool(TOOL, "binder-get", ANI, TAE+BASE, WORK/"base.tae"); print(tool(COPY, "tae-section-copy", WORK/"base.tae", BASE, WORK/"spec.json", WORK/"class.tae"))
    tool(TOOL, "binder-set", ANI, TAE+CLASS, f"a{CLASS}.tae", WORK/"class.tae")
    tool(TOOL, "binder-get", BEH, GRAPH, WORK/"graph_in.hkx"); print(tool(COPY, "graph-section-copy", WORK/"graph_in.hkx", BASE, CLASS, WORK/"graph.hkx")); tool(TOOL, "binder-replace", BEH, GRAPH, WORK/"graph.hkx")
    shutil.copy2(HI, WORK/"hi_in.dcx"); tool(TOOL, "nr-append-anims", WORK/"hi_in.dcx", OUT/"motions/hkx", HI, WORK/"append.json")
    spec = trident_spec(); tool(TOOL, "binder-get", ANI, TAE, WORK/"a00.tae"); spec["hide_donor"] = str(WORK/"a00.tae"); (WORK/"spec65.json").write_text(json.dumps(spec))
    tool(TOOL, "binder-get", ANI, TAE+SPEAR, WORK/"base36.tae"); print(tool(COPY, "tae-section-copy", WORK/"base36.tae", SPEAR, WORK/"spec65.json", WORK/"class65.tae"))
    tool(TOOL, "binder-set", ANI, TAE+TRIDENT_CLASS, f"a{TRIDENT_CLASS}.tae", WORK/"class65.tae")
    tool(TOOL, "binder-get", BEH, GRAPH, WORK/"graph_in.hkx"); print(tool(COPY, "graph-section-copy", WORK/"graph_in.hkx", SPEAR, TRIDENT_CLASS, WORK/"graph65.hkx")); tool(TOOL, "binder-replace", BEH, GRAPH, WORK/"graph65.hkx")
    names()
    tool(TOOL, "binder-get", ANI, TAE+CLASS, WORK/"check.tae"); assert (WORK/"check.tae").read_bytes() == (WORK/"class.tae").read_bytes()


def rows():
    import loot_merge, regulation as R
    from param_codec import schema_for
    sys.path.insert(0, str(ROOT/"tools/weapons")); from bonus import bonus
    data, version = R.tables(R.DB); wep = R.Raw(data["EquipParamWeapon"]); codec = schema_for(ROOT, "NR", "EquipParamWeapon", version); custom, custom_codec = R.Raw(data["EquipParamCustomWeapon"]), schema_for(ROOT, "NR", "EquipParamCustomWeapon", version)
    empty = {f"lotItem{f}0{j}": 0 for f in ("Id", "Category", "BasePoint", "Num") for j in range(2, 9)}; out = []
    keep = "rarity materialSetId reinforceTypeId reinforceShopCategory levelSyncCorrectId sellValue saleValue reinforcePrice baseChangePrice".split()
    def add(param, i, src, **v): out.append({"param": param, "id": i, "copy_from": src, "from": "streams", "set": v})
    beh, atk = R.Raw(data["BehaviorParam_PC"]), R.Raw(data["AtkParam_Pc"]); sets = {}
    for k, (var, push) in enumerate(SETS.items()):
        assert not any(100000000+var*1000 <= i < 100000000+var*1000+1000 for i in beh.by_id), var
        for i in [i for i in beh.by_id if 100200000 <= i < 100201000]:
            j = i-100200000; own = 92710000+k*1000+j
            if j in (0, 120, 200, 320): add("AtkParam_Pc", own, 200000+j, atkPhysCorrection=100, atkMagCorrection=100, atkFireCorrection=100, atkThunCorrection=100, atkDarkCorrection=100, knockbackDist=push[j in (120, 320)]); assert own not in atk.by_id
            add("BehaviorParam_PC", 100000000+var*1000+j, i, variationId=var, **({"refId": own} if j in (0, 120, 200, 320) else {}))
    buff = dict(spCategory=0, vfxId=-1, **{f"{t}DamageCutRate": 1. for t in ("slash", "blow", "thrust", "neutral", "magic", "fire", "thunder", "dark")})     # 125: a native short attack buff of the player
    for i, f in STRENGTH.items(): add("SpEffectParam", i, 125, **buff, effectEndurance=.6, **{f"{t}AttackRate": f for t in ("physics", "magic", "fire", "thunder", "dark")})
    # the empty hand while the trident is away: not drawn, and a jab with nothing does next to nothing
    add("SpEffectVfxParam", AWAY, 8060, **{f"enchantStartDmyId_{j}": -1 for j in range(8)}); add("SpEffectParam", AWAY, 125, **{**buff, "vfxId": AWAY}, effectEndurance=9., **{f"{t}AttackRate": .12 for t in ("physics", "magic", "fire", "thunder", "dark")})
    for n, (key, name, rarity, attack, kind) in enumerate(ITEMS):
        src = {"sword": 2000000, "bow": 40000000, "crossbow": 43000000, "trident": 16000000}[kind]; look = dict(wepmotionCategory={"sword": CLASS, "trident": TRIDENT_CLASS}[kind], attachEffectId=-1) if kind in ("sword", "trident") else {}
        if look: look.update(spAtkcategory=0, heroID=0, heroMovesetOverrideID=0, heroBehaviorVariationID=-1)   # the donor spear is in special attack group 203: its heavy attack (203030505) played instead of our throw
        if kind == "sword": look["behaviorVariationId"] = 5247 if key == "mc_sword_netherite" else 5246
        d = ids(n); tier = codec.decode(wep.by_id[DONOR[rarity]][2]); assert tier["rarity"] == rarity, key
        base = codec.decode(wep.by_id[src][2]); origin = {k: d["id"] if v == src else v for k, v in base.items() if k.startswith("originEquipWep")}
        add("EquipParamWeapon", d["id"], src, **{k: tier[k] for k in keep}, **origin, **look, attackBasePhysics=attack, equipModelId=d["model"], iconId=d["icon"],
            sortId=d["id"], swordArtsTableId=-1, swordArtsParamId=10, enableSparringGrounds=1, sparringGroundsEventFlagId=0)
        add("EquipParamCustomWeapon", d["id"], src, targetWeaponId=d["id"], swordArtsTableId=-1, **bonus(custom, custom_codec, src, rarity))
        add("ItemTableParam", d["leaf"], loot_merge.LEAF_ROW, itemCategory=6, itemId=d["id"], chanceWeight=100)
        add("ItemLotParam_map", d["id"], 0, lotItemId01=d["id"], lotItemCategory01=2, lotItemBasePoint01=1000, lotItemNum01=1, getItemFlagId01=0, **empty)
        add("SpEffectParam", d["trigger"], 2, effectEndurance=1.5, vfxId=-1)
        (ROOT/f"data/weapons/{key}.json").write_text(json.dumps({"comment": "Written by tools/weapons/block/stage.py", "runner": "native", "key": key,
            "weapon": {**d, "name": name, "caption": text(kind, key), "tier": rarity}}, indent=1)+"\n", encoding="utf-8")
        if kind == "trident":
            f = ROOT/f"data/weapons/{key}.json"; j = json.loads(f.read_text(encoding="utf-8")); _, _, _, power, loyalty = TRIDENTS[key]
            j["weapon"]["throw"] = {"attack": round(power*json.loads((ROOT/"data/streams/native_share.json").read_text(encoding="utf-8"))["native_share"], 1), "upgrade": THROW_UP[rarity], "loyalty": loyalty, "release": {str(TRIDENT_CLASS*1000000+a): t for a, t in RELEASE.items()}}; f.write_text(json.dumps(j, indent=1)+"\n", encoding="utf-8")
        if kind == "trident": j["weapon"]["throw"]["away_effect"] = AWAY; j["weapon"]["throw"]["events"] = list(EVENTS); f.write_text(json.dumps(j, indent=1)+"\n", encoding="utf-8")
        if kind == "sword":
            f = ROOT/f"data/weapons/{key}.json"; j = json.loads(f.read_text(encoding="utf-8"))
            j["weapon"]["chop"] = {"points": POINTS[key], "strength": {str(i): v for i, v in STRENGTH.items()}}; f.write_text(json.dumps(j, indent=1)+"\n", encoding="utf-8")
        if kind == "crossbow":
            k = list(CROSSBOWS).index(key); _, _, _, shots, pierce, reload = CROSSBOWS[key]
            if shots > 1 or pierce:                             # its own bolts: a resident effect shifts the bolt's behaviour set, like the native magic crossbow (1948)
                var, eff, bullet = VARIATION+41+k, 66990800+k, 92820000+k; out[-5]["set"]["residentSpEffectId"] = eff
                add("SpEffectParam", eff, 1948, arrowBehaviorOffset=var-VARIATION, spAttribute=254, invocationConditionsStateChange1=0)
                add("Bullet", bullet, BOLT, isPenetrateChr=pierce, numShoot=shots, **(dict(shootAngle=-10, shootAngleInterval=10) if shots > 1 else {}))
                for j in (300, 400): add("BehaviorParam_PC", 100000000+var*1000+j, 100000000+VARIATION*1000+j, variationId=var, refId=bullet)
            f = ROOT/f"data/weapons/{key}.json"; j = json.loads(f.read_text(encoding="utf-8")); j["weapon"]["reload_speed"] = reload; f.write_text(json.dumps(j, indent=1)+"\n", encoding="utf-8")
    dest = WORK/"data" if SCRATCH else OUT/"data"; dest.mkdir(parents=True, exist_ok=True); w = [ids(n)["id"] for n in range(len(ITEMS))]       # the shared one also holds the Valheim rows
    (dest/"rows.json").write_text(json.dumps({"rows": out, "edit": []}, indent=1), encoding="utf-8")
    (dest/"names.json").write_text(json.dumps({"WeaponName": {str(i): s[0] for i, s in zip(w, [x[1:] for x in ITEMS])}, "WeaponCaption": {str(i): text(x[4], x[0]) for i, x in zip(w, ITEMS)}}, indent=1), encoding="utf-8")
    print(len(out), "rows")


def icons():
    """the item's own sprite as menu pictures, same file names as the guns' (tools/streams/bowgun_icons.py)"""
    import zipfile
    from PIL import Image
    import weapon_mhw, models
    dest = OUT/"data/icons/menu"; dest.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(models.ENV.jar) as z:
        for n, (key, *_, kind) in enumerate(ITEMS):
            img = models.sprite(z, models.SPRITE[key] if kind == "sword" else {"bow": "item/bow", "crossbow": "item/crossbow_standby", "trident": "item/trident"}[kind])
            for kind, px in (("hi", 1024), ("low", 512), ("atlas", 160)):
                f = dest/f"mhw_icon_{ids(n)['icon']}_{kind}.dds"
                if f.exists(): continue
                inner = px*13//16//16*16; card = Image.new("RGBA", (px, px)); card.paste(img.resize((inner, inner), Image.NEAREST), ((px-inner)//2,)*2)
                if kind == "atlas": card.save(f.with_suffix(".png"))
                weapon_mhw.bc7_dds(card, f, mips=False)
    print(len(list(dest.glob("*.dds"))), "icon files")


if __name__ == "__main__":
    if not SCRATCH: r = subprocess.run([sys.executable, str(ROOT/"tools/nightwatch/stage.py")], capture_output=True, text=True); print(r.stdout.strip()[-200:]); assert r.returncode == 0, r.stderr[-400:]
    moveset(); rows(); icons()
    for p in [*(OUT/"models").glob("wp_a_917*.partsbnd.dcx"), *(OUT/"models").glob("wp_a_918*.partsbnd.dcx")]: shutil.copy2(p, FILES/"parts"/p.name)
    print(len(list((FILES/"parts").glob("wp_a_91[78]*"))), "part files")
    # the five Valheim weapons join the same stream; they hold ids(19) .. ids(23), so new ITEMS here must start at ids(24)
    assert len(ITEMS) <= 19, "ids(19) .. ids(23) belong to tools/weapons/viking/stage.py"
    if not SCRATCH: r = subprocess.run([sys.executable, str(ROOT/"tools/weapons/viking/stage.py")], capture_output=True, text=True); print(r.stdout.strip()[-300:]); assert r.returncode == 0, r.stderr[-600:]
