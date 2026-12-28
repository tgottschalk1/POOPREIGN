"""data/nightwatch_ids.json: picks the ids of the guns, strikes and old call-ins and proves the ones of docs/GUNS_V2.md free. It only fails, it never renumbers.

    tools/.venv/Scripts/python.exe tools/nightwatch/data/make_ids.py [--check] [--data data]      # default folder: data/guns_v2

The first four guns and the four call-ins (OLD) are installed since 2026-12-26 and keep their ids: only their rows are ours already, so only NEW ids are
proven, against game, the base build, our mod, every staged stream, the block and viking weapons and (read only) the built test copy. Once the new rows are
merged into a build, --check finds that build's own copies: they are listed as "ours already", not as clashes."""
import json, os, re, sys
from pathlib import Path
import place
from used_ids import ROOT, used
sys.path.insert(0, str(ROOT/"tools/streams"))
import regulation as R  # noqa: E402
from param_codec import schema_for  # noqa: E402

WEAPONS = ("nw_cinderhail", "nw_gravebloom", "nw_longvigil", "nw_kilnmouth")
NEW = ("ar_dustwarden", "ar_tollkeeper", "ar_palisade", "ar_threshold", "ar_stillwater", "ar_lastword", "ar_kingsfall", "ar_wasp", "ar_curfew", "ar_ironvow")   # order fixes the ids: only append
ROCKETS = ("nw_kilnmouth", "ar_kingsfall")
STRIKES = ("st_skylance", "st_titan", "st_marching", "st_judgement", "st_ironrain", "st_widowbell", "st_scatter", "st_talon")
GOODS = ("ci_fallingstar", "ci_ploughline", "ci_lantern", "ci_hearth")
ROLES = ("idle aim walk_f walk_b walk_l walk_r fire_auto fire_heavy reload_mag reload_shell_in reload_shell_one reload_shell_out charge_loop "
         "dive_f dive_b dive_l dive_r prone_idle prone_fire prone_crawl prone_roll_l prone_roll_r prone_up throw_beacon "
         "fire_charged prone_fire_charged").split()   # the last two: fire_heavy / prone_fire with judge 101, for a fully charged Longvigil
CLIPS = 860000
PATH = place.DATA/"nightwatch_ids.json"
BUILT = Path("C:/GameMashups/PoopreignSoloTest/mod")       # only read
INSTALLED = {CLIPS+(n+1)*10+plus for n in range(len(ROLES)) for plus in (0, 1, 2)}                                    # in the build of 2026-12-26: ours already
ROLES += "fire_pump fire_bolt fire_revolver prone_bolt prone_pump prone_reload reload_belt reload_break reload_revolver".split()     # GUNS_V2: 860270 ... 860350; only append
# guns that are held differently have their own versions of the motions they use; all guns of a set carry the same ids (shared id + 1 / + 2)
STAND = "idle aim walk_f walk_b walk_l walk_r throw_beacon"
LOW = "dive_f dive_b dive_l dive_r prone_idle prone_fire prone_crawl prone_reload prone_roll_l prone_roll_r prone_up"
SETS = {"pistol": (1, ("ar_curfew", "ar_ironvow"), f"{STAND} fire_heavy fire_revolver reload_mag reload_revolver {LOW}"),
        "launcher": (2, ROCKETS, f"{STAND} fire_heavy reload_mag reload_shell_in reload_shell_one reload_shell_out {LOW}")}


def build():
    w = {k: dict(weapon=92610000+n*10000, model=9161+n, sort=92610000+n*10000, variation=9261+n, absorp=9161+n, icon=29161+n,
                 trigger=66990761+n, award_event=9990761+n, attack_base=9261000+n*1000, custom=92610000+n*10000, lot=92610000+n*10000,
                 leaf=460000200+n) for n, k in enumerate(WEAPONS)}
    w |= {k: dict(weapon=93010000+n*10000, model=9231+n, sort=93010000+n*10000, variation=9271+n, absorp=9231+n, icon=29211+n,
                  trigger=66990901+n, award_event=9990811+n, attack_base=9271000+n*1000, custom=93010000+n*10000, lot=93010000+n*10000,
                  leaf=460000250+n) for n, k in enumerate(NEW)}
    g = {k: 2003900+n*10 for n, k in enumerate(GOODS)} | {k: 2003940+n*5 for n, k in enumerate(STRIKES)}
    b = {k: {"shot": x["attack_base"]+100} | ({"blast": x["attack_base"]+101} if k in ROCKETS else {}) for k, x in w.items()}
    b["nw_longvigil"]["charged"] = 9263101                 # no longer used (no charging since GUNS_V2); the row stays
    b |= {"ci_fallingstar": {"blast": 9265100}, "ci_ploughline": {"blast": 9265110}, "ci_lantern": {"shot": 9265120}}
    b |= {k: {"blast": 9281100+n*10} for n, k in enumerate(STRIKES)}          # reserved: no rows
    e = {"ci_fallingstar": {"use": 92650000}, "ci_ploughline": {"use": 92650010}, "ci_lantern": {"use": 92650020},
         "ci_hearth": {"use": 92650030, "heal": 92650031}, "gunner": {"safe": 92650032}} | {k: {"use": 92650040+n*10} for n, k in enumerate(STRIKES)}
    clips = {r: CLIPS+(n+1)*10 for n, r in enumerate(ROLES)}
    own = {k: {r: clips[r]+plus for r in rs.split()} for plus, guns, rs in SETS.values() for k in guns}
    return {"comment": "Written by tools/nightwatch/data/make_ids.py, which also proves every id free. AtkParam_Pc rows have the id of their bullet; "
                       "BehaviorParam_PC = 100000000 + variation * 1000 + (bullet % 1000). 'effects' are SpEffectParam rows. Bullets of ci_* / st_* are only reserved. "
                       "Clips up to 860999 are reserved for more gun motions; guns of one set (pistol, launcher) carry the same gun_clips.",
            "weapons": w, "goods": g, "bullets": b, "effects": e,
            "goods_icons": {k: 29171+n for n, k in enumerate(GOODS)} | {k: 29221+n for n, k in enumerate(STRIKES)},
            "goods_lots": {k: 92650000+n*10 for n, k in enumerate(GOODS)} | {k: 92650100+n*10 for n, k in enumerate(STRIKES)},
            "goods_leaves": {k: 460000210+n for n, k in enumerate(GOODS)} | {k: 460000260+n for n, k in enumerate(STRIKES)},
            "strike_table": 460000268,                                   # one table with the eight strikes; chests, strong enemies and shops point to it
            "goods_awards": {k: dict(trigger=66990765+n, award_event=9990765+n) for n, k in enumerate(GOODS)}
                            | {k: dict(trigger=66990911+n, award_event=9990821+n) for n, k in enumerate(STRIKES)},   # lab: callin give:<key>, menu "Give"
            "retired_goods": list(GOODS),                                # rows stay for old saves; no drops, shops or menu
            "clips": clips, "gun_clips": own,                            # guns of one set share their ids: count them once
            "ranges": {"weapon": [[92610000, 92649999], [93010000, 93109999]], "model": [[9161, 9164], [9231, 9240]], "variation": [[9261, 9264], [9271, 9280]],
                       "attack_and_bullet": [[9261000, 9265999], [9271000, 9281999]], "goods": [2003900, 2003979], "speffect": [92650000, 92650119],
                       "trigger": [[66990761, 66990768], [66990901, 66990918]], "award_event": [[9990761, 9990768], [9990811, 9990828]],
                       "icon": [[29161, 29174], [29211, 29228]], "item_table": [[460000200, 460000219], [460000250, 460000269]], "clip": [CLIPS, CLIPS+999]}}


def fresh(d):
    """the part of the ids that is new in GUNS_V2"""
    pick = lambda x, keys: {k: v for k, v in x.items() if k in keys}
    return {"weapons": pick(d["weapons"], NEW), "goods": pick(d["goods"], STRIKES), "bullets": pick(d["bullets"], NEW+STRIKES), "effects": pick(d["effects"], STRIKES),
            "goods_icons": pick(d["goods_icons"], STRIKES), "goods_lots": pick(d["goods_lots"], STRIKES), "goods_leaves": pick(d["goods_leaves"], STRIKES) | {"mix": d["strike_table"]},
            "goods_awards": pick(d["goods_awards"], STRIKES), "clips": {i: i for x in (d["clips"], *d["gun_clips"].values()) for i in x.values() if i not in INSTALLED}}


def wanted(d):
    """{param: ids}"""
    ws, bl = d["weapons"].values(), [i for x in d["bullets"].values() for i in x.values()]
    var = {k: x["variation"] for k, x in d["weapons"].items()}
    return {"EquipParamWeapon": [x["weapon"]+u for x in ws for u in range(16)], "EquipParamCustomWeapon": [x["custom"] for x in ws],
            "WepAbsorpPosParam": [x["absorp"] for x in ws], "EquipParamGoods": list(d["goods"].values()), "Bullet": bl, "AtkParam_Pc": bl,
            "BehaviorParam_PC": [100000000+var[k]*1000+i for k in var for i in range(1000)],
            "SpEffectParam": [x["trigger"] for x in ws]+[x["trigger"] for x in d["goods_awards"].values()]+[i for x in d["effects"].values() for i in x.values()],
            "ItemLotParam_map": [x["lot"] for x in ws]+list(d["goods_lots"].values()),
            "ItemTableParam": [x["leaf"] for x in ws]+list(d["goods_leaves"].values())}


def prove(d):
    d = fresh(d); folders, streams = [R.DB, ROOT/"mod", R.GAME], [ROOT/"extracted/streams", ROOT/"extracted/block", ROOT/"extracted/nightwatch/data"]
    built = R.Raw(R.tables(BUILT)[0]["EquipParamWeapon"]).by_id if (BUILT/"regulation.bin").exists() else {}
    if built and not any(x["weapon"] in built for x in d["weapons"].values()): folders.append(BUILT)
    else: print("the test copy is missing or already holds the new guns: not compared with it")
    own = {(p, i) for p, ids in wanted(d).items() for i in ids}                      # our own staged rows.json is no clash
    bad, n, u = [], 0, used([f for f in folders if f == BUILT], ROOT/"extracted/block")
    for param, ids in wanted(d).items():
        if len(set(ids)) != len(ids): bad.append((param, "repeated"))
        for i in ids:
            n += 1
            if i in u[param]: bad.append((param, i, sorted(u[param][i])))
    # values inside rows: variation, model, icon, absorb row
    fields = {"EquipParamWeapon": {"behaviorVariationId": "variation", "equipModelId": "model", "iconId": "icon", "absorpParamId": "absorp"},
              "EquipParamGoods": {"iconId": "icon"}, "EquipParamAccessory": {"iconId": "icon"}, "EquipParamAntique": {"iconId": "icon"},
              "EquipParamProtector": {"iconIdM": "icon", "iconIdF": "icon"}, "SwordArtsParam": {"iconId": "icon"}, "MagicParam": {"iconId": "icon"}}
    mine = {"variation": {x["variation"] for x in d["weapons"].values()}, "model": {x["model"] for x in d["weapons"].values()},
            "absorp": {x["absorp"] for x in d["weapons"].values()}, "icon": {x["icon"] for x in d["weapons"].values()} | set(d["goods_icons"].values())}
    seen = 0
    for folder in folders:
        data, v = R.tables(folder)
        for param, fs in fields.items():
            if param not in data: continue
            s = schema_for(ROOT, "NR", param, v)
            for i, row in R.Raw(data[param]).by_id.items():
                r = s.decode(row[2]); seen += 1
                for f, kind in fs.items():
                    if r.get(f) in mine[kind]: bad.append((param, i, f, r[f]))
    for f in (f for s in streams for f in s.rglob("rows*.json")):
        if "probe" in f.parts: continue
        doc = json.loads(f.read_text(encoding="utf-8-sig"))
        for r in (doc.get("rows", [])+doc.get("edit", []) if isinstance(doc, dict) else []):
            for fld, kind in fields.get(r.get("param"), {}).items():
                if r.get("set", {}).get(fld) in mine[kind] and (r["param"], r["id"]) not in own: bad.append((f.name, r["id"], fld))
    # menu icon names, weapon part files, clip names / states
    icons = b"|".join(b"%05d" % i for i in mine["icon"])
    files = 0
    for folder in (*folders, *(ROOT/"extracted/streams").glob("*/files")):
        for p in (folder/"parts").glob("wp_a_*"):
            files += 1
            if int(re.search(r"wp_a_(\d+)", p.name)[1]) in mine["model"]: bad.append(("part", str(p)))
        for p in (folder/"menu").glob("00_solo_*.tpfbhd"):
            files += 1
            if m := re.findall(b"MENU_Knowledge_("+icons+b")", p.read_bytes().replace(b"\0", b"")): bad.append(("menu icon", str(p), m[:3]))
        for p in (folder/"action").glob("*nameid.txt"):
            files += 1
            if m := [x for x in re.findall(rb"Event(860\d{3})\b", p.read_bytes()) if int(x) in d["clips"].values()]: bad.append(("state", str(p), m[:3]))
    from weapons_common import binder
    for folder in (*folders, *(ROOT/"extracted/streams").glob("*/files")):
        for p in (folder/"menu").glob("01_common_*.sblytbnd.dcx"):
            files += 1
            if m := re.findall(b"MENU_ItemIcon_("+icons+b")", b"".join(bytes(e.data) for e in binder(p).entries)): bad.append(("atlas icon", str(p), m[:3]))
    # numbers written in our own sources and data
    lit, text = {str(i) for k in ("weapon", "trigger", "award_event") for i in (x[k] for x in d["weapons"].values())} | {str(i) for i in d["goods"].values()} \
        | {str(i) for x in d["bullets"].values() for i in x.values()} | {str(i) for x in d["effects"].values() for i in x.values()} | {str(i) for i in d["clips"].values()}, 0
    for top in ("src", "tools", "data"):
        for p in (ROOT/top).rglob("*"):
            if p.suffix not in (".py", ".cpp", ".hpp", ".h", ".json", ".sh", ".cs") or not p.is_file(): continue
            rel = p.relative_to(ROOT).as_posix()
            if any(s in rel for s in ("nightwatch", "/nw_", "gunner", "callins", "/ar_", "guns_v2", "/.venv/", "/obj/", "/bin/", "smithbox")) or p.stat().st_size > 30_000_000: continue
            text += 1
            if hit := lit & set(re.findall(r"(?<![\d.])\d{6,8}(?![\d.])", p.read_text(encoding="utf-8", errors="ignore"))): bad.append(("source", rel, sorted(hit)))
    print(f"{n} row ids in {len(wanted(d))} tables, {seen} decoded rows, {files} staged files, {text} source files:", "ALL FREE" if not bad else "CLASHES")
    for b in bad[:40]: print("  ", b)
    return not bad


if __name__ == "__main__":
    d = build()
    ok = prove(d)
    if ok and "--check" not in sys.argv:
        t = PATH.with_suffix(".tmp"); t.write_text(json.dumps(d, indent=1)+"\n", encoding="utf-8"); os.replace(t, PATH); print("wrote", PATH)
    sys.exit(not ok)
