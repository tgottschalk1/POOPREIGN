"""Generate POOPREIGN's vanilla content pools and map context from Nightreign's own regulation tables.

    tools/.venv/Scripts/python.exe tools/poopreign/export_vanilla.py [--refresh]

Reads extracted/nightreign/params/*.json (NrTool param-json of the game's regulation.bin; --refresh re-exports them)
and Smithbox's English row names, and writes:
  data/poopreign/map_m60.json        every attach point of the expedition map: type, position, and the tiles /
                                     encounter pieces + variations the game itself ever places there (compatibility)
  data/poopreign/pools/vanilla.json  vanilla content entries for the six pools (nightlord, night1, night2, field_boss,
                                     poi, roaming); difficulty ratings are PLACEHOLDERS (rating "placeholder") until the
                                     owner rates them - see docs/POOPREIGN.md

How the vanilla game builds an expedition (the facts these files rest on):
  NightBossMenuParam            one row per Nightlord expedition (+ row 100 The Deep of Night: random Nightlord by
                                depthNChanceWeight)
  MapPatternSet                 per Nightlord x map variant: pattern weight, the Night 1 / Night 2 boss candidates
                                (night{1,2}BossModifierN = boss ids 400-449 / 11000+)
  LotResultSmallBaseAndSpot     per precomputed pattern: attach point -> small-base map (tile / encounter piece) +
                                variation (its enemy set) + modifier (castle basement boss id)
  SmallBaseMapVariationParam    the pieces: 46xx Field Boss - X, 468x Basement Boss - X, 47xx-49xx Night Boss - X,
                                modifier2/3 = the boss id
  SmallBaseAndSpotAttachPoint   the attach points (names: Night Boss -, Field Boss -, Major Base -, Minor Base -,
                                Evergaol -, Night Horde -, Castle -) with world grid + position
"""
import argparse
import collections
import json
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PARAMS = ROOT / "extracted/nightreign/params"
NAMES = ROOT / "tools/smithbox/Assets/PARAM/NR/Param Row Names/English"
OUT = ROOT / "data/poopreign"
NEEDED = ("NightBossMenuParam", "MapPatternSet", "LotResultSmallBaseAndSpot", "SmallBaseMapVariationParam",
          "SmallBaseAndSpotAttachPoint", "SmallBaseAndSpotDefine")


def refresh():
    PARAMS.mkdir(parents=True, exist_ok=True)
    tool = ROOT / "tools/NrTool/bin/out/NrTool.exe"
    for p in NEEDED:
        subprocess.run([str(tool), "param-json", p, str(PARAMS / f"{p}.json")], cwd=ROOT / "tools/smithbox", check=True)


def rows(p):
    return json.loads((PARAMS / f"{p}.json").read_text())["rows"]


def names(p):
    path = NAMES / f"{p}.json"
    if not path.exists():
        return {}
    d = json.loads(path.read_text(encoding="utf-8"))
    return {e["ID"]: (e["Entries"][0] if e["Entries"] else "") for e in d["Entries"]}


def slug(text):
    s = "".join(c.lower() if c.isalnum() else "_" for c in text).strip("_")
    while "__" in s:
        s = s.replace("__", "_")
    return s or "unnamed"


def attach_type(name, piece_kinds=None):
    """The attach point's role: from its name ('[Great Hollow] Field Boss - ...' counts as 'Field Boss - ...'), else from
    what the game places there (a spot that only ever gets Field Boss pieces is a field boss slot)."""
    name = name.split("] ", 1)[-1] if name.startswith("[") else name
    t = _named_type(name)
    if t == "other" and piece_kinds:
        top, n = piece_kinds.most_common(1)[0]
        if n * 2 >= sum(piece_kinds.values()):
            t = {"Field Boss": "field_boss", "Basement Boss": "castle_basement", "Night Boss": "boss_tower", "Boss Raid": "event"}.get(top, t)
    return t


def _named_type(name):
    for prefix, t in (("Night Boss", "night_boss"), ("Field Boss", "field_boss"), ("Castle - Basement", "castle_basement"),
                      ("Castle - Rooftop", "castle_rooftop"), ("Castle - Castle", "castle"), ("Starter Major Base", "major_base"),
                      ("Major Base", "major_base"), ("Starter Minor Base", "minor_base"), ("Minor Base", "minor_base"),
                      ("Evergaol", "evergaol"), ("Night Horde", "night_horde"), ("Event", "event")):
        if name.startswith(prefix):
            return t
    return "other"


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--refresh", action="store_true", help="re-export the params from the game's regulation.bin")
    a = ap.parse_args()
    if a.refresh or not all((PARAMS / f"{p}.json").exists() for p in NEEDED):
        refresh()
    an, lrn, vn, mn = names("SmallBaseAndSpotAttachPoint"), names("LotResultSmallBaseAndSpot"), names("SmallBaseMapVariationParam"), names("NightBossMenuParam")
    variations = {r["id"]: r for r in rows("SmallBaseMapVariationParam")}

    # ---- map context: attach points and what the game places there
    placed = collections.defaultdict(lambda: collections.defaultdict(set))  # attach -> map -> {variation}
    tile_name = {}
    for r in rows("LotResultSmallBaseAndSpot"):
        f = r["fields"]
        if f["attachId"] <= 0 or f["smallBaseMapId"] <= 0:
            continue
        placed[f["attachId"]][f["smallBaseMapId"]].add(f["variationId"])
        tile_name.setdefault(f["smallBaseMapId"], (lrn.get(r["id"]) or "").split(": ", 1)[-1])
    # one physical slot per position: the DLC map variant repeats every attach point at id + 2000 (same area, grid and
    # position); the plan picks once per slot and the integration writes every alias
    piece_kind = lambda mid: (vn.get(mid, "") or "").split(" - ")[0]
    slots = {}
    for r in rows("SmallBaseAndSpotAttachPoint"):
        f = r["fields"]
        kinds = tuple(sorted({piece_kind(m) for m in placed.get(r["id"], {})}))  # rooftop / basement share a position
        key = (f["areaNo"], f["gridXNo"], f["gridZNo"], round(f["posX"], 1), round(f["posY"], 1), round(f["posZ"], 1), kinds)
        slots.setdefault(key, []).append(r)
    points = []
    for key, group in slots.items():
        group.sort(key=lambda r: r["id"])
        first, f = group[0], group[0]["fields"]
        name = next((an.get(r["id"]) for r in group if an.get(r["id"], "").strip(" -")), an.get(first["id"], ""))
        if name.startswith("[Great Hollow]"):
            continue  # POOPREIGN plans Limveld only
        pieces = collections.defaultdict(set)
        for r in group:
            for m, v in placed.get(r["id"], {}).items():
                pieces[m] |= v
        kinds = collections.Counter(piece_kind(m) for m in pieces)
        points.append({"id": first["id"], "aliases": [r["id"] for r in group[1:]], "name": name, "type": attach_type(name, kinds),
                       "area": f["areaNo"], "grid": [f["gridXNo"], f["gridZNo"]],
                       "pos": [round(f["posX"], 2), round(f["posY"], 2), round(f["posZ"], 2)], "entity": f["attachPointEntityId"],
                       "pieces": {str(m): sorted(v) for m, v in sorted(pieces.items())}})
    points.sort(key=lambda p: p["id"])
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "map_m60.json").write_text(json.dumps({
        "comment": "Generated by tools/poopreign/export_vanilla.py from the game's regulation (SmallBaseAndSpotAttachPoint + every "
                   "LotResultSmallBaseAndSpot pattern). pieces = small-base map id -> the variations the game itself places at that "
                   "attach point: the vanilla compatibility rule for POI / field boss selection.",
        "piece_names": {str(k): v for k, v in sorted(tile_name.items())}, "attach_points": points}, indent=1) + "\n")

    entries = []

    def entry(id_, name, pools, difficulty, spawn, **kw):
        e = {"id": id_, "name": name, "source": "Nightreign", "pools": pools, "difficulty": difficulty, "rating": "placeholder",
             "weight": kw.pop("weight", 100), "spawn": spawn}
        e.update(kw)
        entries.append(e)

    # ---- Nightlords (NightBossMenuParam): the base expeditions, Everdark Sovereign variants from loop 2
    for r in rows("NightBossMenuParam"):
        if not (0 <= r["id"] <= 7 or 10 <= r["id"] <= 16):
            continue  # Limveld base/Everdark only; no Harmonia, Straghess or Deep of Night
        name = mn.get(r["id"], f"Nightlord {r['id']}")
        everdark = name.startswith("[")
        entry(f"vanilla.nightlord.{slug(name)}", name, ["nightlord"], 9 if everdark else 7,
              {"type": "nightlord", "menu_row": r["id"]}, **({"min_loop": 2} if everdark else {}))

    # ---- Night 1 / Night 2 bosses: MapPatternSet candidate lists; names from the Night Boss pieces carrying the id
    boss_name = {}
    for vid, v in variations.items():
        n = vn.get(vid, "")
        for k in ("modifier2", "modifier3"):
            m = v["fields"][k]
            if m > 0 and n.startswith("Night Boss"):
                boss_name.setdefault(m, n.split(" - ", 1)[-1])
    for vid, v in variations.items():
        n = vn.get(vid, "")
        m = v["fields"]["modifier2"]
        if m > 0 and n:
            boss_name.setdefault(m, n.split(" - ", 1)[-1])
    night = {1: collections.Counter(), 2: collections.Counter()}
    for r in rows("MapPatternSet"):
        f = r["fields"]
        for n in (1, 2):
            for i in range(1, 17):
                m = f[f"night{n}BossModifier{i}"]
                if m > 0:
                    night[n][m] += 1
    for m in sorted(set(night[1]) | set(night[2])):
        pools = [p for p, n in (("night1", 1), ("night2", 2)) if m in night[n]]
        name = boss_name.get(m, f"Night boss {m}")
        entry(f"vanilla.night.{m}_{slug(name)}", name, pools, 3 if pools == ["night1"] else 6,
              {"type": "night_boss", "modifier": m}, locations=["night_boss"], enabled=False,
              comment=f"in {sum(night[n][m] for n in (1, 2))} vanilla Night candidate lists. Disabled: the night pools come from the "
                      "design workbook (encounters.json), and the game draws its own vanilla night boss from a boot-time copy of MapPatternSet")

    # ---- field bosses: the encounter pieces the game places at Field Boss / castle attach points
    by_type = collections.defaultdict(set)
    for p in points:
        for m in p["pieces"]:
            by_type[int(m)].add(p["type"])
    for mid in sorted(by_type):
        n = vn.get(mid, "") or tile_name.get(mid, "")
        types = sorted(by_type[mid])
        if any(t in ("field_boss", "castle_basement", "castle_rooftop") for t in types) and mid in variations and piece_kind(mid) in ("Field Boss", "Basement Boss"):
            entry(f"vanilla.field.{mid}_{slug(n)}", n.split(" - ", 1)[-1] or f"Field boss {mid}", ["field_boss"], 4,
                  {"type": "vanilla_piece", "small_base_map": mid}, locations=types)

    # ---- POI enemy groups: each tile's variations (the enemy sets the game ships for that tile)
    for mid in sorted(by_type):
        types = sorted(by_type[mid])
        if not any(t in ("major_base", "minor_base", "evergaol") for t in types):
            continue
        vars_ = sorted({v for p in points for m, vs in p["pieces"].items() if int(m) == mid for v in vs})
        for v in vars_:
            entry(f"vanilla.poi.{mid}.{v}", f"{tile_name.get(mid, mid)} (variation {v})", ["poi"], 3,
                  {"type": "vanilla_variation", "small_base_map": mid, "variation": v}, locations=types,
                  requires_piece=mid)

    # ---- roaming (vanilla demonstration): the Night Horde pieces at their attach points
    for mid in sorted(by_type):
        if "night_horde" in by_type[mid] and not by_type[mid] & {"field_boss", "major_base", "minor_base", "night_boss"}:
            entry(f"vanilla.horde.{mid}_{slug(tile_name.get(mid, str(mid)))}", tile_name.get(mid, f"Night horde {mid}"), ["roaming"], 4,
                  {"type": "vanilla_piece", "small_base_map": mid}, locations=["night_horde"])

    (OUT / "pools").mkdir(exist_ok=True)
    (OUT / "pools/vanilla.json").write_text(json.dumps({
        "comment": "Generated by tools/poopreign/export_vanilla.py - vanilla Nightreign content. Difficulty ratings are placeholders "
                   "(night1-only bosses 3, night2 6, field 4, POI 3, hordes 4, Nightlords 7 / Everdark 9) until rated by the owner; "
                   "override any field in pools/overrides.json instead of editing this generated file.",
        "entries": entries}, indent=1) + "\n")
    c = collections.Counter(p for e in entries for p in e["pools"])
    print(f"{len(points)} attach points, {len(entries)} vanilla entries: {dict(c)}")


if __name__ == "__main__":
    main()
