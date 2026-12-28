"""Stream "loop": uncapped level, enemy scaling effects and the endless run's data.

    tools/.venv/Scripts/python.exe tools/streams/loop_stream.py          -> extracted/streams/loop/{rows.json, root/, REPORT.md}
    tools/.venv/Scripts/python.exe tools/streams/loop_stream.py --check   only compares with what is written

Every value is computed from the untouched game's own rows (heroes, stat families, curves).
"""
import json, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT/"tools/streams"), str(ROOT/"tools/poopreign")]
import regulation as R  # noqa: E402
import gen_levels as L  # noqa: E402
import runs_great_hollow as hollow  # noqa: E402

OUT = ROOT/"extracted/streams/loop"
CAP = 999
RATES = ("physicsAttackPowerRate", "magicAttackPowerRate", "fireAttackPowerRate", "thunderAttackPowerRate", "darkAttackPowerRate")
TARGETS = ("Self", "Friend", "Enemy", "Player", "AI", "Live", "Ghost")
MENU_FIELDS = ("unlockEventFlag", "expeditionNameId", "bossNameId", "defeatEventFlag", "sortId", "expeditionBackgroundId")
LAYOUT_FIELDS = ("weight", "patternCount", "chaosMatchWeight")


class Table:
    def __init__(self, name, data, version):
        self.raw = R.Raw(data[name]); self.schema = R.schema_for(ROOT, "NR", name, version); self.name = name
    def __getitem__(self, i): return self.schema.decode(self.raw.by_id[i][2])
    def ids(self): return [r[0] for r in self.raw.rows]


def families(ids):
    """First ids of the stat families with the four vanilla key frames (level 1, 2, 12, 15): heroes and the relics' stat changes."""
    have = set(ids)
    return [i for i in sorted(have) if i % 1000 == 0 and {i+1, i+2, i+3} <= have and i-1 not in have]


def build():
    data, version = R.tables(R.DB); vanilla, _ = R.tables(R.GAME); ours, _ = R.tables(ROOT/"mod")
    hero, graph, spe = (Table(n, data, version) for n in ("HeroStatusParam", "CalcCorrectGraph", "SpEffectParam"))
    rows, edits, notes = [], [], []
    # 1. level key frames
    taken = set(hero.ids()); base_frames = {}
    for base in families(taken):
        l12, l15 = hero[base+2], hero[base+3]
        if (l12["totalLevel"], l15["totalLevel"]) != (12, 15):
            raise SystemExit(f"HeroStatusParam {base}: unexpected key frames")
        frames = L.keyframes(l12, l15, 1.0, CAP)
        if base < 300000: base_frames[base//10000] = frames
        for n, (level, values) in enumerate(frames):
            i = base+4+n
            if i in taken: raise SystemExit(f"HeroStatusParam {i} is taken")
            taken.add(i); rows.append(dict(param="HeroStatusParam", id=i, copy_from=base+3, **{"from": "streams"}, set={"totalLevel": level, **values}))
    notes.append(f"level key frames: {len(rows)} rows for {len(families(hero.ids()))} stat families ({len(base_frames)} heroes, the rest stat changes)")
    # 2. cap and curves
    p = Table("PlayerCommonParam", data, version)[0]; now = (p[L.CAP_FIELDS[0]] & 255) | (p[L.CAP_FIELDS[1]] & 255) << 8
    lo, hi = CAP & 255, CAP >> 8
    edits.append(dict(param="PlayerCommonParam", id=0, set={L.CAP_FIELDS[0]: lo-256 if lo > 127 else lo, L.CAP_FIELDS[1]: hi}))
    notes.append(f"level cap {now} -> {CAP}")
    curves = 0
    for i in L.ATTRIBUTE_GRAPHS:
        change = L.extend_graph(graph[i])
        if change: edits.append(dict(param="CalcCorrectGraph", id=i, set=change)); curves += 1
    notes.append(f"{curves} attribute curves continue from 99 to 127")
    # 3. attack per level: the same rows as the old standalone, from the game's heroes
    stats = {i: hero[i] for i in hero.ids()}
    curve = {**graph[0], **(L.extend_graph(graph[0]) or {})}
    rate, attack = L.attack_rows(stats, base_frames, curve, CAP)
    for r in attack:
        r.pop("name"); r["from"] = "streams"; rows.append(r)
    notes.append(f"attack +{rate:.2%} of the level 15 attack per level, {len(attack)} effects")
    # 4. enemy scaling
    cfg = json.loads((ROOT/"data/poopreign/roguelike.json").read_text(encoding="utf8")); s = cfg["loop"]["enemy_scaling"]
    common = {"effectEndurance": -1.0, "bGameClearBonus": 0, **{f"vowType{k}": 1 for k in range(16)}, **{f"effectTarget{t}": 1 for t in TARGETS}}
    for k in range(1, s["hp_steps"]+1):
        rows.append(dict(param="SpEffectParam", id=s["hp_effect_base"]+k, copy_from=5255, **{"from": "streams"}, set={**common, "maxHpRate": round(s["step"]**k, 5)}))
    for k in range(1, s["damage_steps"]+1):
        rows.append(dict(param="SpEffectParam", id=s["damage_effect_base"]+k, copy_from=5255, **{"from": "streams"}, set={**common, **{f: round(s["step"]**k, 5) for f in RATES}}))
    notes.append(f"enemy scaling: {s['hp_steps']} HP and {s['damage_steps']} damage effects")
    # free ids: the game, ours (the standalone's own level effects may be replaced) and the other streams
    own = range(L.ATTACK_EFFECT_BASE, L.ATTACK_EFFECT_BASE+1000)
    used = {n: set(R.Raw(data[n]).by_id) | set(R.Raw(vanilla[n]).by_id) for n in ("SpEffectParam",)}
    used["SpEffectParam"] |= {i for i in R.Raw(ours["SpEffectParam"]).by_id if i not in own}
    for f in (ROOT/"extracted/streams").glob("*/rows.json"):
        if f.parent.name != "loop":
            used["SpEffectParam"] |= {r["id"] for r in json.loads(f.read_text(encoding="utf8")).get("rows", []) if r["param"] == "SpEffectParam"}
    bad = [r["id"] for r in rows if r["param"] == "SpEffectParam" and r["id"] in used["SpEffectParam"]]
    if bad: raise SystemExit(f"SpEffectParam ids already used: {bad[:8]}")
    # 4b. plain Limveld only (owner, 2026-12-27): no Shifting Earth layout can be drawn, the Great Hollow least of all
    layout_ids = Table("MapPatternSet", data, version).ids()
    earth = [i for i in layout_ids if i % 10]
    edits += [dict(param="MapPatternSet", id=i, set=dict(weight=0, chaosMatchWeight=0)) for i in earth]
    notes.append(f"{len(earth)} Shifting Earth layouts can no longer be drawn")
    # every value must survive the real encoder
    cache = {n: Table(n, data, version) for n in {r["param"] for r in rows+edits}}
    for r in rows+edits:
        t = cache[r["param"]]; src = t.raw.by_id[r.get("copy_from", r["id"])][2]
        back = t.schema.decode(t.schema.encode(r["set"], src))
        for k, v in r["set"].items():
            if abs(back[k]-v) > 1e-4*max(1, abs(v)): raise SystemExit(f"{r['param']} {r['id']} {k}: {v} became {back[k]}")
    # 5. what the DLL needs to recognise the game's tables in memory
    known = json.loads((ROOT/"data/poopreign/params.json").read_text(encoding="utf8")); found = {}
    for name, fields in (("NightBossMenuParam", MENU_FIELDS), ("MapPatternSet", LAYOUT_FIELDS)):
        t = Table(name, data, version); ids = t.ids(); d = dict(known["params"][name]); old = d["fingerprint"]
        if d["row_size"] != t.raw.size: raise SystemExit(f"{name}: row size {t.raw.size}, layout says {d['row_size']}")
        d["fingerprint"] = {"count": len(ids), "first": ids[:len(old["first"])], "last": ids[-1]}
        final = {i: t[i] for i in ids}   # with the edits of the other streams: run this one last
        for f in (ROOT/"extracted/streams").glob("*/rows.json"):
            for e in json.loads(f.read_text(encoding="utf8")).get("edit", []):
                if e.get("param") == name and "set" in e: final[e["id"]].update(e["set"])
        for e in edits:   # and our own: the switched off Shifting Earths made the DLL refuse the whole table (2026-12-27)
            if e["param"] == name: final[e["id"]].update(e["set"])
        d["checks"] = [{"row": i, "field": f, "value": final[i][f]} for i in ids[::max(1, len(ids)//8)] for f in fields if f in d["fields"]]
        found[name] = d
    cfg["loop"]["enabled"] = True; cfg["loop"].pop("comment", None)
    menu, layouts = Table("NightBossMenuParam", data, version), Table("MapPatternSet", data, version)
    for n in cfg["loop"]["nightlords"]:
        if n["menu_row"] not in menu.ids(): raise SystemExit(f"Nightlord row {n} is not in the game")
        boss = n["menu_row"] % 10 if n["menu_row"] != 18 else 8
        first = boss*10 if boss < 8 else 1000+boss*10
        limveld = [i for i in layouts.ids() if i//10 == first//10 and i not in cfg["loop"]["great_hollow_rows"] and layouts[i]["weight"] > 0]
        if not limveld: raise SystemExit(f"{n}: no Limveld layout")
    # the game's tables carry no row names: which layouts belong to the Great Hollow says LotResultMapPatternFlag
    class Db:
        def table(self, name): x = Table(name, data, version); return {i: x[i] for i in x.ids()}
    db = Db(); patterns = hollow.patterns(db)
    rows_there = sorted({r["patternSetId"] for r in db.table("LotResultMapPatternFlag").values() if r["patternId"] in patterns})
    if rows_there != cfg["loop"]["great_hollow_rows"]: raise SystemExit(f"Great Hollow rows are {rows_there}")
    open_rows = {e["id"] for e in edits if e["param"] == "MapPatternSet"}
    if set(rows_there)-open_rows: raise SystemExit("a Great Hollow layout can still be drawn")
    notes.append("every Nightlord has Limveld layouts; Great Hollow rows " + ", ".join(map(str, rows_there)))
    params = {"comment": "Generated by tools/streams/loop_stream.py from the game's regulation.", "params": found}
    return dict(rows=rows, edit=edits, drop=[]), cfg, params, notes


def main(check=False):
    rows, cfg, params, notes = build(); data = OUT/"root/data/poopreign"
    files = {OUT/"rows.json": rows, data/"roguelike.json": cfg, data/"params.json": params}
    text = {f: json.dumps(j, indent=1) + "\n" for f, j in files.items()}
    text[OUT/"REPORT.md"] = "# Stream loop\n" + "".join(f"- {n}\n" for n in notes)
    for f, t in text.items():
        if check:
            if not f.exists() or f.read_text(encoding="utf8") != t: raise SystemExit(f"out of date: {f}")
        else: f.parent.mkdir(parents=True, exist_ok=True); f.write_text(t, encoding="utf8", newline="\n")
    print("\n".join(notes)); print("up to date" if check else f"{len(rows['rows'])} rows, {len(rows['edit'])} edits written")


if __name__ == "__main__":
    main("--check" in sys.argv)
