"""Adds the bowguns (data/weapons/mhw_*.json with "runner": "gun") on top of the staged `weapons` stream.

    tools/.venv/Scripts/python.exe tools/daybreak/weapons_stream.py      # first: the stream without guns
    tools/.venv/Scripts/python.exe tools/daybreak/bowgun_stage.py [--check]

Writes only under extracted/daybreak/weapons/. The files it extends are kept in bowgun/base, so it can run again; a new
weapons_stream.py run is noticed (its files carry no gun clips) and becomes the new base."""
import json
from pathlib import Path
import re
import shutil
import sys

from weapons_common import OUT, ROOT, entries, original, tool
from weapons_player import A00, GRAPH, dump_tae, names
import weapon_mhw
import weapon_model

FILES, GUN = OUT / "files", OUT / "bowgun"
BASE, WORK = GUN / "base", GUN / "work"
TOUCHED = ("files/chr/c0000.anibnd.dcx", "files/chr/c0000.behbnd.dcx", "files/chr/c0000_a00_hi.anibnd.dcx",
           "files/action/eventnameid.txt", "files/action/statenameid.txt", "rows.json", "root/data/weapons/daybreak_damage.json")


def guns():
    return [p for p in sorted((ROOT / "data/weapons").glob("mhw_*.json"))
            if json.loads(p.read_text(encoding="utf-8")).get("runner") == "gun"]


def base():
    """clean copies of the stream's files"""
    ids = {json.loads(p.read_text(encoding="utf-8"))["weapon"]["id"] for p in guns()}
    fresh = not ids & {r["id"] for r in json.loads((OUT / "rows.json").read_text(encoding="utf-8"))["rows"]}
    for rel in TOUCHED:
        if fresh:
            (BASE / rel).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(OUT / rel, BASE / rel)
        else:
            shutil.copy2(BASE / rel, OUT / rel)
    print("base:", "new from weapons_stream" if fresh else "kept copies")


def player(info):
    ani, beh = FILES / "chr/c0000.anibnd.dcx", FILES / "chr/c0000.behbnd.dcx"
    donor = WORK / "nr_a23.tae"
    tool("binder-get", original("chr/c0000.anibnd.dcx"), A00 + 23, donor)
    for p in guns():
        weapon_mhw.use(p)
        weapon_mhw.tae(WORK, ani, {a: m for a, m in info.items() if m["data"] == p.name}, donor, with_switch=False)
    hi = FILES / "chr/c0000_a00_hi.anibnd.dcx"
    clash = {n for _, n in entries(hi)} & {f"a000_{a:06d}.hkx" for a in info}
    if clash:
        raise SystemExit(f"clip names in use: {sorted(clash)}")
    tool("nr-append-anims", BASE / "files/chr/c0000_a00_hi.anibnd.dcx", WORK / "clips/c0000_a00_hi", hi, WORK / "append.json")
    (WORK / "graph_in.hkx").write_bytes(next(d for (i, _), d in entries(beh).items() if i == GRAPH))
    (WORK / "events.json").write_text(json.dumps([{"id": a, "loop": m["loop"]} for a, m in sorted(info.items())]))
    tool("graph-event-add", WORK / "graph_in.hkx", "Event60492", WORK / "events.json", WORK / "graph.hkx")
    tool("binder-replace", beh, GRAPH, WORK / "graph.hkx")
    for fname, prefix in (("eventnameid.txt", "W_Event"), ("statenameid.txt", "Event")):
        data = (FILES / "action" / fname).read_bytes().rstrip(b"\0")
        got = names(data)
        num, seen, lines = max(int(i) for i, _ in got), {n for _, n in got}, []
        for a in sorted(info):
            n = f"{prefix}{a}".encode()
            if n in seen:
                raise SystemExit(f"{fname}: {n} exists")
            num += 1
            lines.append(b'%-4d = "%s"\r\n' % (num, n))
        data = re.sub(rb"(?m)^Num(\s*)= \d+", lambda m: b"Num" + m[1] + b"= %d" % num, data, count=1)
        data = data.rstrip(b"\r\n") + b"\r\n" + b"".join(lines)
        (FILES / "action" / fname).write_bytes(data + b"\0" * (-len(data) % 16))


def loot(doc, new, tiers):
    """guns in the same weapon pools, with the same weight, as the other MHW weapons of their tier"""
    import loot_weapons as L
    from weapons_common import DB
    from weapons_rows import Reg
    part = {"rows": new, "edit": []}
    keep, L.LEAF = L.LEAF, L.LEAF + 100
    try:
        own = {r["id"]: r["set"] for r in new if r["param"] == L.W}
        leaves = L.weapon_rows(part, Reg(DB), tiers)
        for r in part["rows"]:   # weapon_rows replaces the whole set: put model, icon, hang row and variation back
            if r["param"] == L.W:
                r["set"] = {**own[r["id"]], **r["set"]}
    finally:
        L.LEAF = keep
    tier_of = {L.LEAF + i: t for i, (_, (_, t, _)) in enumerate(sorted(L.roster().items()))}
    pools = 0
    for e in doc["edit"]:
        if e["param"] != L.T or not e.get("prepend"):
            continue
        t = tier_of[e["prepend"][0]["itemId"]]
        extra = [dict(itemCategory=7, itemId=leaves[i], chanceWeight=e["prepend"][0]["chanceWeight"]) for i, (_, x, _) in tiers.items() if x == t]
        e["prepend"] += extra
        pools += bool(extra)
    print(f"loot: {len(leaves)} guns in {pools} pools, tiers {sorted(t for _, t, _ in tiers.values())}")
    return part["rows"]


def rows():
    path = OUT / "rows.json"
    doc = json.loads(path.read_text(encoding="utf-8"))
    dmg_path = OUT / "root/data/weapons/daybreak_damage.json"
    dmg = json.loads(dmg_path.read_text(encoding="utf-8"))
    have = {(r["param"], r["id"]) for r in doc["rows"]}
    from loot_damage import native
    from weapons_rows import Reg, game
    from weapons_common import DB
    rates = native(Reg(DB), game())[0]

    def damage(tier, cls, clips=None):  # [upgrade][level - 1] HP per motion value: weapon_model.py says what a gun may do per second
        k = weapon_model.gun_factor(cls, weapon_model.gun_rates(weapon_mhw.config()["gun"], clips))
        return [[round(k * dps, 7) for dps in levels] for levels in rates[tier]]
    new, tiers = [], {}
    for p in guns():
        weapon_mhw.use(p)
        w = weapon_mhw.config()["weapon"]
        mine = weapon_mhw.params()
        for v in weapon_mhw.config().get("variants", []):  # own item, model and award; moveset, bullets and icon of the class
            for r in (x for x in weapon_mhw.params() if x["param"] in ("EquipParamWeapon", "ItemLotParam_map", "SpEffectParam")):
                r = {**r, "id": v["trigger"] if r["param"] == "SpEffectParam" else v["id"], "set": dict(r["set"])}
                if r["param"] == "EquipParamWeapon":
                    r["set"]["equipModelId"] = v["model"]
                elif r["param"] == "ItemLotParam_map":
                    r["set"]["lotItemId01"] = v["id"]
                mine.append(r)
        for i, rarity, clips in ((w["id"], 1, None), *((v["id"], v["mhw"]["rarity"], v["clips"]) for v in weapon_mhw.config().get("variants", []))):
            tiers[i] = (w["class"], sum(rarity > x for x in (3, 6, 10)) if rarity > 1 else 0, rarity)
            dmg[str(i)] = damage(tiers[i][1], w["class"], clips)
        for r in mine:
            if (r["param"], r["id"]) in have:
                raise SystemExit(f"row in use: {r['param']} {r['id']}")
            have.add((r["param"], r["id"]))
            new.append({"param": r["param"], "id": r["id"], "copy_from": r["copy_from"], "from": "ours", "set": r["set"]})
    doc["rows"] += loot(doc, new, tiers)
    path.write_text(json.dumps(doc, indent=0) + "\n", encoding="utf-8")
    text = {}  # merged into the item names by chr_shared.py
    for p in guns():
        weapon_mhw.use(p)
        for fmg, t in weapon_mhw.text().items():
            text.setdefault(fmg, {}).update(t)
        w = weapon_mhw.config()["weapon"]
        for v in weapon_mhw.config().get("variants", []):
            text["WeaponName"][str(v["id"])] = v["name"]
            text["WeaponCaption"][str(v["id"])] = w["caption"]
    (OUT / "names.json").write_text(json.dumps(text, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    dmg_path.write_text(json.dumps(dmg, indent=1) + "\n", encoding="utf-8")


def all_parts():
    """part files of the gun in use and of its variants"""
    out = weapon_mhw.parts()
    for v in weapon_mhw.config().get("variants", []):
        for s in ("", "_l"):
            out[f"parts/wp_a_{v['model']:04d}{s}.partsbnd.dcx"] = ROOT / f"extracted/mhw/weapons/wp_a_{v['model']:04d}{s}.partsbnd.dcx"
    return out


def check(info):
    """the staged files themselves: TAE entries, bullet rows, clips, states, parts"""
    bad = []
    probe = WORK / "check_a00.tae"
    probe.write_bytes(next(d for (i, _), d in entries(FILES / "chr/c0000.anibnd.dcx").items() if i == A00))
    tae, before = dump_tae(probe), WORK / "base_a00.tae"
    before.write_bytes(next(d for (i, _), d in entries(BASE / "files/chr/c0000.anibnd.dcx").items() if i == A00))
    lost = set(dump_tae(before)) - set(tae)
    clips = {n for _, n in entries(FILES / "chr/c0000_a00_hi.anibnd.dcx")}
    old = {n for _, n in entries(BASE / "files/chr/c0000_a00_hi.anibnd.dcx")}
    states = (FILES / "action/statenameid.txt").read_bytes()
    table = {(r["param"], r["id"]): r for r in json.loads((OUT / "rows.json").read_text(encoding="utf-8"))["rows"]}
    if lost or old - clips:
        bad.append(("lost entries", sorted(lost)[:5], sorted(old - clips)[:5]))
    shots = 0
    for p in guns():
        weapon_mhw.use(p)
        c = weapon_mhw.config()
        for role, aid, *_ in weapon_mhw.roles():
            if aid not in tae or f"a000_{aid:06d}.hkx" not in clips or f'"Event{aid}"'.encode() not in states:
                bad.append((p.name, role, aid, "entry / clip / state"))
                continue
            for e in (e for e in tae[aid]["events"] if e["type"] == 1):
                judge = int(e["params"]["Behavior Judge ID"])
                b = table.get(("BehaviorParam_PC", 100000000 + c["weapon"]["variation"] * 1000 + judge))
                b = b and table.get(("Bullet", b["set"]["refId"])) if b and b["set"]["refType"] == 1 else None
                if not b or ("AtkParam_Pc", b["set"]["atkId_Bullet"]) not in table:
                    bad.append((p.name, role, judge, "bullet rows"))
                shots += 1
        for rel in all_parts():
            if not (FILES / rel).exists():
                bad.append((p.name, rel))
    print("ALL OK" if not bad else "NOT OK", f"{len(info)} gun clips, {shots} shot events, {len(tae)} a00 entries", bad[:6])
    return not bad


def main():
    WORK.mkdir(parents=True, exist_ok=True)
    try:
        info = {}
        for p in guns():
            weapon_mhw.use(p)
            info |= weapon_mhw.clips(WORK)
        if "--check" not in sys.argv:
            base()
            player(info)
            rows()
            for p in guns():
                weapon_mhw.use(p)
                for rel, src in all_parts().items():
                    shutil.copy2(src, FILES / rel)
            for p in guns():  # sounds: tools/weapons/mhw_bowgun_audio.py
                pack, dst = ROOT / "extracted/mhw/audio/bowgun_pack" / p.stem, FILES / "audio" / p.stem
                if not (pack / "audio.json").exists():
                    print("no sound pack for", p.stem)
                    continue
                shutil.rmtree(dst, ignore_errors=True)
                shutil.copytree(pack, dst)
        return check(info)
    finally:
        weapon_mhw.use(weapon_mhw.GS_DATA)


if __name__ == "__main__":
    sys.exit(not main())
