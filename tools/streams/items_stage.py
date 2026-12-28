"""Build the addon-only passive catalog, event sources and stat rows. No package writes."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "extracted/streams/items"
OUT.mkdir(exist_ok=True, parents=True)
os.environ["USERPROFILE"] = str(OUT)  # keep soulstruct logs inside staging
sys.path.insert(0, str(ROOT/"tools/streams"))
from loop_stream import R, RATES, Table, TARGETS  # noqa: E402

# Overlay priority follows build_addon. Match by part name within each map,
# never by a lot ID shared by other treasure, shops or enemies.
PROBE = """
using SoulsFormats;
var maps = new Dictionary<string,string>();
foreach (string dir in args)
    foreach (string file in Directory.GetFiles(dir,"m*.msb.dcx"))
        maps[Path.GetFileName(file)] = file;
var flags = new SortedSet<long>();
foreach (var file in maps.Values) {
    var map = MSB_NR.Read(file);
    var chests = map.Events.Treasures.Where(t => t.InChest == 1 && t.ItemLotID > 0)
        .Select(t => t.TreasurePartName).ToHashSet();
    foreach (var a in map.Events.ObjActs)
        if (a.EventFlagID > 0 && a.EventFlagID < 2147483647 && chests.Contains(a.ObjActPartName))
            flags.Add(a.EventFlagID);
}
Console.WriteLine(System.Text.Json.JsonSerializer.Serialize(flags));
"""


def chest_flags():
    p = OUT/"probe"
    p.mkdir(exist_ok=True)
    nr = ROOT/"tools/NrTool/bin/out"
    (p/"Program.cs").write_text(PROBE)
    (p/"probe.csproj").write_text(f"""<Project Sdk="Microsoft.NET.Sdk">
<PropertyGroup><OutputType>Exe</OutputType><TargetFramework>net10.0</TargetFramework><ImplicitUsings>enable</ImplicitUsings></PropertyGroup>
<ItemGroup><Reference Include="Andre.SoulsFormats"><HintPath>{nr}/Andre.SoulsFormats.dll</HintPath></Reference></ItemGroup>
</Project>""")
    subprocess.run(["dotnet", "build", "-o", "out", "-v:q"], cwd=p, check=True,
                   env=dict(os.environ, DOTNET_CLI_HOME=str(p)))
    for dll in nr.glob("oo2core*win64.dll"):
        shutil.copy2(dll, p/"out")
    dirs = [ROOT/"extracted/nightreign/native_encounters", R.DB, OUT.parent/"encounters/files"]
    empty = [str(d) for d in dirs if not any((d/"map/mapstudio").glob("m*.msb.dcx"))]
    if empty: raise SystemExit(f"no maps in {empty}: run encounters_stream.py first")
    flags = json.loads(subprocess.check_output(["dotnet", "probe.dll", *(d/"map/mapstudio" for d in dirs)], cwd=p/"out"))
    assert 30008202 in flags and len(flags) > 300
    return flags


# Each private behavior has its own complete projectile graph. Copy even the
# invisible carriers (including interval children), preserving the engine's
# dummies, search parameters, sounds, hit timing, FXR and status references.
PAYLOADS = {
    # state 275: (attachment, root bullet)
    8450002: (8450000, 12480000), 8450102: (8450100, 12441000),
    8530101: (8530100, 40000010), 8530201: (8530200, 40000015),
    8460102: (8460100, 12612050), 8460502: (8460500, 12691000),
    8460302: (8460300, 12301000), 8630402: (8630400, 12501000),
    8630802: (8630800, 12641050), 7033404: (7033400, 900503070),
    1464000: (None, 10464002),
}


def cast_rows(items, table, add, taken, vanilla, version):
    attach, spe, behavior, bullet, attack = map(table, (
        "AttachEffectParam", "SpEffectParam", "BehaviorParam_PC", "Bullet", "AtkParam_Pc"))
    original = {z.name: Table(z.name, vanilla, version) for z in (attach, spe, behavior, bullet, attack)}
    damage = ("atkPhys", "atkMag", "atkFire", "atkThun", "atkDark")
    edges = ("HitBulletID", "intervalCreateBulletId")
    casts = [i for i in items if i["effect"] == "cast"]
    assert [i["source"] for i in casts] == list(PAYLOADS)
    audit = {}
    for index, item in enumerate(casts):
        src, start = item["source"], item["row"]
        assert start == 1970000000 + 10000*index
        parent, root = PAYLOADS[src]
        chain = []
        def record(z, i):
            x = z[i]
            chain.append((z.name, i, i in original[z.name].raw.by_id and original[z.name][i] == x))
            return x
        if parent:
            a = record(attach, parent)
            if src == 7033404:
                assert a["allowGuardian"] and spe[7033403]["replaceSpEffectId"] == src
            else:
                assert a["passiveSpEffectId_1"] == parent
                record(spe, parent)
                if 8450000 <= parent < 8470000:
                    assert record(spe, parent+1)["cycleOccurrenceSpEffectId"] == src
                elif 8530000 <= parent < 8540000:
                    assert spe[parent]["cycleOccurrenceSpEffectId"] == src
        x = record(spe, src)
        assert x["stateInfo"] == 275 and x["saveCategory"] == -1
        bid = x["behaviorId"]
        r = record(behavior, bid)
        assert r["refType"] == 1 and r["refId"] == root
        graph, hits = {}, {}
        def visit(i):
            if i <= 0 or i in graph:
                return
            v = graph[i] = record(bullet, i)
            j = v["atkId_Bullet"]
            if j not in hits:
                hits[j] = record(attack, j)
            assert not (v["isHitBothTeam"] or hits[j]["friendlyTarget"] or hits[j]["selfTarget"]), (i, j)
            for edge in edges:
                visit(v[edge])
        visit(root)
        assert len(graph) < 100 and len(hits) < 100
        assert any(h[f] for h in hits.values() for f in damage)
        assert any(v["sfxId_Bullet"] > 0 for v in graph.values())
        audit[item["id"]] = dict(chain=chain, behavior=bid, dummy=x["dmypolyId"],
            bullets={i: {k: v[k] for k in (*edges, "atkId_Bullet", "sfxId_Bullet", "sfxId_Hit",
                        "seId_Bullet1", "seId_Bullet2", "seId_Hit", "seId_Flick", "spEffectId0")} for i,v in graph.items()},
            attacks={i: {k: v[k] for k in damage if v[k]} for i,v in hits.items()})
        for step in range(50):
            row = start + step
            more = (step+1)**.7 - 1  # diminishing stacks: Effective(n) - 1 in src/poopreign/items.cpp
            base = start + step*100
            bullet_ids = {i: base+k for k,i in enumerate(graph)}
            atk_ids = {i: base+k for k,i in enumerate(hits)}
            # Match Magic 4640's instantaneous payload. No weapon/relic
            # gate, periodic scheduler, replacement chain or shared category.
            add(spe, taken[spe.name], row, src, dict(behaviorId=row, effectEndurance=0.,
                motionInterval=0., spCategory=0, replaceSpEffectId=-1, isPeriodicEffect=0,
                invocationConditionsStateChange1=0, bCurrHPIndependeMaxHP=0, isWaitModeDelete=0))
            add(behavior, taken[behavior.name], row, bid, dict(refId=bullet_ids[root]))
            for i, v in graph.items():
                values = {k: bullet_ids[v[k]] for k in edges if v[k] > 0}
                values["atkId_Bullet"] = atk_ids[v["atkId_Bullet"]]
                if i == 12480004:
                    extra = min(20, max(0, step-1))
                    values.update(life=2.3+.1*extra, hitRadius=.5+.02*extra, hitRadiusMax=.9+.04*extra)
                if i == 40000010:
                    assert v["numShoot"] == 9 and v["isNonDependenceMagicForFunnleNum"]
                    values["numShoot"] = min(9, 3+int(1.5*more+.5))
                if i in (40000010, 40000015, 10464002):
                    # The originals live forever. Expire unspent blades
                    # before the next volley, even without a valid target.
                    assert v["life"] == -1
                    values["life"] = item["cooldown"]/(1+more*(.38 if i==40000010 else .08))*.9
                add(bullet, taken[bullet.name], bullet_ids[i], i, values)
            for i, v in hits.items():
                values = {k: int(v[k]*(1+.25*more)+.5) for k in damage if v[k]}
                add(attack, taken[attack.name], atk_ids[i], i, values)
    (OUT/"cast_audit.json").write_text(json.dumps(audit, indent=2))



def native_rows(data, vanilla, version, spe, npc, rows, taken):
    used, npc_used = taken[spe.name], taken[npc.name]
    def add(table, taken, i, src, values):
        if i in taken:
            raise ValueError(f"{table.name} collision {i}")
        taken.add(i)
        back = table.schema.decode(table.schema.encode(values, table.raw.by_id[src][2]))
        assert all(abs(back[k]-x) < .00001 for k, x in values.items())
        rows.append(dict(param=table.name, id=i, copy_from=src, **{"from": "game"}, set=values))

    def table(name):
        return Table(name, data, version)

    stock = Table("SpEffectParam", vanilla, version)
    fx, bullets = table("SpEffectVfxParam"), table("Bullet")
    magic = table("Magic")
    assert magic[4640]["refId1"] == 10464000 and bullets[10464000]["HitBulletID"] == 10464001
    assert bullets[10464001]["spEffectId0"] == 1464000 and spe[1464000]["stateInfo"] == 275
    behavior = table("BehaviorParam_PC")[spe[1464000]["behaviorId"]]
    assert behavior["refType"] == 1 and behavior["refId"] == 10464002
    assert bullets[10464002]["numShoot"] == 3 and bullets[10464002]["sfxId_Bullet"] == 523272
    assert bullets[10464002]["HitBulletID"] == 10464003 and bullets[10464003]["sfxId_Bullet"] == 523043
    assert spe[8450103]["freezeAttackPower"] == 5 and spe[1501000]["freezeAttackPower"] == 50
    assert table("EquipParamGoods")[1100]["refId_default"] == 3953
    assert table("EquipParamAccessory")[2040]["spEffectId_1"] == 320400
    assert [magic[i]["refId1"] for i in (6050,6260,6450,6460,6470,6840)] == [
        1605000,1627000,1645000,1646000,1647000,1685000]
    sources = [1645000, 1646000, 1647000, 3953, 1685000, 1605000, 320400, 1627000]
    items = json.loads((ROOT/"data/poopreign/items.json").read_text(encoding="utf8"))["items"]
    cast_rows(items, table, add, taken, vanilla, version)
    native = [x for x in items if x["effect"] == "native"]
    assert [x["source"] for x in native] == sources
    for item in native:
        i = item["source"]
        x = spe[i]
        assert x == stock[i] and x["saveCategory"] == -1
        # Preserve native state and VFX/SE. Separate body
        # wards from category 151.
        values = dict(effectEndurance=item["duration"], spCategory=0,
                      isExtendSpEffectLife=0, isContractSpEffectLife=0)
        visual = fx[x["vfxId"]]
        assert visual["midstSfxId"] > 0 and visual["playCategory"] < 8
        if i == 320400:  # trigger on kill instead of the talisman's low-health condition
            values.update(conditionHp=-1, stateInfo=0, bCurrHPIndependeMaxHP=0, displayIconForPermamentEffect=0)
        if i == 3953:
            values.update(changeSaRecoveryVelocity=1.)
        add(spe, used, item["row"], i, values)

    buddy = table("BuddyParam")[27000000]
    page = buddy["npcParamId"]
    assert page == buddy["npcThinkParamId"] == 137030000 and npc[page]["teamType"] == 47
    assert table("NpcThinkParam")[page]["battleGoalID"] == 370300 and buddy["activeSpEffectId"] == 705060
    for name, key in (("NpcParam", page), ("NpcThinkParam", page), ("BuddyParam", 27000000)):
        assert table(name)[key] == Table(name, vanilla, version)[key]
    attacks = table("AtkParam_Npc")
    behaviors = table("BehaviorParam")
    refs = [b for i in behaviors.ids() if (b := behaviors[i])["variationId"] == npc[page]["behaviorVariationId"]]
    assert len(refs) == 16
    for b in refs:
        j = b["refId"]
        if b["refType"] == 0:
            assert not attacks[j]["friendlyTarget"]
        elif b["refType"] == 1:
            seen, todo = set(), [j]
            while todo:
                j = todo.pop()
                if j <= 0 or j in seen:
                    continue
                seen.add(j)
                bullet = bullets[j]
                assert not bullet["isHitBothTeam"] and not attacks[bullet["atkId_Bullet"]]["friendlyTarget"]
                todo.extend((bullet["HitBulletID"], bullet["intervalCreateBulletId"]))
    # No payout. Collapse character push radius only, retain map collision and weapon receivers.
    add(npc, npc_used, 99994400, page, dict(chrHitRadius=0., excludeGroupRewardCheck=1, getSoul=0, rewardItemLot_1=-1,
                                         rewardItemLot_2=-1, itemLotId_enemy=-1, itemLotId_map=-1))
    for step in range(1, 61):
        add(spe, used, 99994500+step, 5255, {"maxHpRate": 1+step*.10,
            **{f: 1+step*.05 for f in RATES}, **{f"effectTarget{t}": 1 for t in TARGETS}})


def stage():
    flags = chest_flags()
    data, version = R.tables(R.DB)
    ours, _ = R.tables(ROOT/"mod")
    vanilla, _ = R.tables(R.GAME)
    name = "SpEffectParam"
    spe = Table(name, data, version)
    base = spe[5255]
    assert (base["stateInfo"], base["spCategory"], base["saveCategory"]) == (0, 0, -1)
    # both fields are in use by the game itself (it only ever slows the gauge: 0.5 to 0.9; ours raise it)
    assert spe[7000800]["characterSkillCooldownReduction"] < 1
    assert any(0 < spe[i]["ultimateArtGaugeChargeRate"] < 1 for i in spe.ids())
    taken = {key: set().union(*(R.Raw(d[key]).by_id for d in (data, ours, vanilla)))
             for key in (name, "NpcParam", "BehaviorParam_PC", "Bullet", "AtkParam_Pc")}
    used = taken[name]
    npc = Table("NpcParam", data, version)
    own = Table("NpcParam", ours, version)
    actors = {i: npc[i] for i in npc.ids()}
    for i in own.ids():
        if i not in actors and i//10**6 not in (960, 980):
            actors[i] = own[i]
    order = list(R.STREAMS)
    files = [*OUT.parent.glob("*/rows.json"), *OUT.parent.glob("*/proof/rows.json")]
    for file in sorted(files, key=lambda f: order.index(f.parent.name) if f.parent.name in order else 999):
        if file.parent == OUT:
            continue
        doc = json.loads(file.read_text(encoding="utf8"))
        for section in ("rows", "edit", "drop"):
            for r in doc.get(section, []):
                if r["param"] in taken:
                    taken[r["param"]].add(r["id"])
        if file.parent.name == "proof":  # reserve IDs but keep the production manifest
            continue
        for r in doc.get("rows", []):
            if r["param"] == "NpcParam":
                src = own if r.get("from") == "ours" else actors
                actors[r["id"]] = {**src[r.get("copy_from", r["id"])], **r.get("set", {})}
        for r in doc.get("edit", []):
            if r["param"] == "NpcParam" and r["id"] in actors:
                actors[r["id"]].update(r["set"])
    rewards = {i: x["rewardItemLot_2"] for i, x in actors.items() if x["rewardItemLot_2"] > 0}
    # Teams: 6 enemy, 7 strong enemy, 33 boss (every Nightlord, many great bosses), 9 / 24 hostile people. Only 6 was listed
    # before: no item did anything to a Nightlord (Gnoster test, 2026-12-24).
    enemies = sorted(i for i, x in actors.items() if x["teamType"] in (6, 7, 9, 24, 33) or i in rewards)
    bosses = sorted(i for i, x in actors.items() if x["teamType"] in (7, 33) or i in rewards)
    rows = []
    cuts = [f"{s}DamageCutRate" for s in ("slash", "blow", "thrust", "neutral", "magic", "fire", "thunder", "dark")]
    for group, fields in enumerate([cuts, ["consumeStaminaRate"], ["characterSkillCooldownReduction"], ["ultimateArtGaugeChargeRate"]]):
        for step in range(1, 81):
            i = 99994000 + group*100 + step
            assert i not in used, f"SpEffect collision {i}"
            used.add(i)
            values = {"effectEndurance": -1., "bGameClearBonus": 0, **{f"vowType{k}": 1 for k in range(16)},
                      **{f"effectTarget{t}": 1 for t in TARGETS},
                      **{k: 1 + (1 if group == 3 else -1)*step*.01 for k in fields}}
            back = spe.schema.decode(spe.schema.encode(values, spe.raw.by_id[5255][2]))
            assert all(abs(back[k]-v) < .00001 for k, v in values.items())
            rows.append(dict(param=name, id=i, copy_from=5255, **{"from": "game"}, set=values))
    native_rows(data, vanilla, version, spe, npc, rows, taken)
    assert len({(r["param"], r["id"]) for r in rows}) == len(rows)
    keys = {(r["param"],r["id"]) for r in rows}
    for r in rows:
        values = r["set"]
        for edge, target in (("behaviorId","BehaviorParam_PC"), ("refId","Bullet"),
                             ("HitBulletID","Bullet"), ("intervalCreateBulletId","Bullet"),
                             ("atkId_Bullet","AtkParam_Pc")):
            if edge in values:
                assert (target,values[edge]) in keys
    assert 99994400 not in enemies and 99994400 not in rewards
    dest = OUT/"root/data/poopreign"
    dest.mkdir(parents=True, exist_ok=True)
    pay = {i: actors[i]["getSoul"] for i in rewards if i//10**6 == 960 and actors[i]["getSoul"] > 0}   # our bosses: checked when they fall
    sources = dict(chests=flags, enemies=enemies, bosses=bosses, rewards=rewards, pay=pay)
    (dest/"items_sources.json").write_text(json.dumps(sources))
    shutil.copyfile(ROOT/"data/poopreign/items.json", dest/"items.json")
    (OUT/"rows.json").write_text(json.dumps(dict(rows=rows, edit=[], drop=[])))
    print("Validated against the game, our package and staged rows:", len(rows), "rows.",
          len(flags), "chest flags,", len(rewards), "reward NPCs,", len(enemies), "combat NPCs.")


if __name__ == "__main__":
    stage()
