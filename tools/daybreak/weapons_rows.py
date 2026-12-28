"""Regulation rows of the kept (MONSTER HUNTER: WORLD) weapons for the Daybreak addon -> rows.json.

Kept rows = tools/weapons/weapon_mhw.py params() + cMhwVariants + cMhwGuard; the ELDEN RING weapons' rows are left out.
Base rows are copied from our installed regulation, then loot_weapons adds addon-only tiers and acquisition.
Ids that exist in Daybreak's or the game's tables are reported as
clashes (there are none for the kept set, so nothing is renumbered); references are followed and checked."""
import json

import weapons_common  # noqa: F401  (sets the import paths)
import weapon_mhw
import weapon_params as wp
from param_codec import Table, schema_for
from weapons_common import DB, MOD, OUT, ROOT, Binder, fix, original

SPECS = ROOT / "extracted/sekiro/roster_specs"
# field -> table of the references a weapon row / attack row can follow (0 / -1 = none)
REFS = {
    "EquipParamWeapon": {"absorpParamId": "WepAbsorpPosParam", "swordArtsParamId": "SwordArtsParam", "reinforceTypeId": "ReinforceParamWeapon",
                         "attackElementCorrectId": "AttackElementCorrectParam", "residentSpEffectId": "SpEffectParam",
                         "residentSpEffectId1": "SpEffectParam", "residentSpEffectId2": "SpEffectParam",
                         "spEffectBehaviorId0": "SpEffectParam", "spEffectBehaviorId1": "SpEffectParam", "spEffectBehaviorId2": "SpEffectParam"},
    "AtkParam_Pc": {f"spEffectId{i}": "SpEffectParam" for i in range(5)},
    "ItemLotParam_map": {"lotItemId01": "EquipParamWeapon"},
}


class Reg:
    def __init__(self, folder):
        self.b = Binder.from_bytes(fix(wp.regulation(folder, "NR")))
        self.e, self.v, self.t = {x.stem: x for x in self.b.entries}, int(self.b.signature), {}

    def __getitem__(self, name):
        if name not in self.t:
            self.t[name] = Table(self.e[name].data, schema_for(ROOT, "NR", name, self.v))
        return self.t[name]

    def row(self, name, i):
        t = self[name]
        return t.schema.decode(t.rows[i]) if i in t.rows else None


def game():
    from er_weapons import STEAM
    return Reg(STEAM / "ELDEN RING NIGHTREIGN/Game")


def kept():
    rows = [(r["param"], r["id"]) for r in weapon_mhw.all_params()]
    for f in ("cMhwVariants.json", "cMhwGuard.json"):
        rows += [(r["param"], r["id"]) for r in json.loads((SPECS / f).read_text(encoding="utf-8"))["rows"]]
    return list(dict.fromkeys(rows))


def build():
    ours, db, nr = Reg(MOD), Reg(DB), game()
    rows, problems, notes = kept(), [], []
    print(f"versions: ours {ours.v}, Daybreak {db.v}, game {nr.v}")
    have = set(rows)
    for p, i in rows:
        if i not in ours[p].rows:
            problems.append(f"{p} {i} is not in our installed regulation")
        for tag, r in (("Daybreak", db), ("game", nr)):
            if i in r[p].rows:
                problems.append(f"{p} {i} exists in {tag}")
    # reference closure
    seen = {}
    for p, i in rows:
        f = ours.row(p, i)
        refs = [(t, f[k]) for k, t in REFS.get(p, {}).items() if f.get(k, -1) > 0]
        if p == "BehaviorParam_PC":
            refs.append(({0: "AtkParam_Pc", 1: "Bullet", 2: "SpEffectParam"}[f["refType"]], f["refId"]))
        for t, j in refs:
            if (t, j) not in have:
                seen.setdefault((t, j), []).append((p, i))
    for (t, j), users in sorted(seen.items()):
        if t == "ReinforceParamWeapon":  # base + level
            pass
        a, b, v = ours.row(t, j), db.row(t, j), nr.row(t, j)
        if b is None:
            (problems if v is None and a is not None else notes).append(f"{t} {j} (used by {users[0]}, {len(users)} rows) missing in Daybreak; ours {a is not None}, game {v is not None}")
        else:
            d = {k: (a[k], b[k]) for k in a if a[k] != b[k]} if a else {}
            notes.append(f"{t} {j}: native row, {len(users)} users" + (f", Daybreak changed {dict(list(d.items())[:6])}" if d else ", same as ours"))
    # behaviour rows an engine lookup could reach by accident
    var = {ours.row(p, i)["behaviorVariationId"] for p, i in rows if p == "EquipParamWeapon"}
    mine = {i for p, i in rows if p == "BehaviorParam_PC"}
    for v in sorted(var):
        lo = 100000000 + v * 1000
        for tag, r in (("Daybreak", db), ("ours", ours)):
            extra = [i for i in r["BehaviorParam_PC"].rows if lo <= i < lo + 1000 and i not in mine]
            if extra:
                problems.append(f"variation {v}: other BehaviorParam_PC rows in {tag}: {extra[:5]}")
        if any(db.row("EquipParamWeapon", i)["behaviorVariationId"] == v for i in db["EquipParamWeapon"].rows):
            problems.append(f"variation {v} used by a Daybreak weapon")
    # attack windows: every judge id the TAE uses has a row
    for path in weapon_mhw.datafiles():
        weapon_mhw.use(path)
        w = weapon_mhw.config()["weapon"]
        for role in weapon_mhw.attack_roles():
            if 100000000 + w["variation"] * 1000 + weapon_mhw.judge_of(role) not in mine:
                problems.append(f"{path.name} {role}: no behaviour row")
    weapon_mhw.use(weapon_mhw.GS_DATA)
    models = {ours.row(p, i)["equipModelId"] for p, i in rows if p == "EquipParamWeapon"}
    icons = {ours.row(p, i)["iconId"] for p, i in rows if p == "EquipParamWeapon"}
    dbw = [db.row("EquipParamWeapon", i) for i in db["EquipParamWeapon"].rows]
    if (m := models & {w["equipModelId"] for w in dbw}):
        problems.append(f"model ids used by Daybreak weapons: {sorted(m)}")
    used_icons = {w["iconId"] for w in dbw}
    for t in ("EquipParamGoods", "EquipParamAccessory", "EquipParamProtector", "SwordArtsParam", "MagicParam", "EquipParamAntique"):
        if t in db.e:
            for i in db[t].rows:
                r = db.row(t, i)
                used_icons |= {v for k, v in r.items() if k.lower().startswith("iconid") and isinstance(v, int)}
    if icons & used_icons:
        problems.append(f"icon ids used by Daybreak: {sorted(icons & used_icons)}")
    out = {"rows": [{"param": p, "id": i, "copy_from": i, "from": "ours", "set": {}} for p, i in rows], "edit": [], "drop": []}
    if problems:
        raise ValueError("\n".join(problems))
    import loot_weapons
    factors, report = loot_weapons.build(out, db, nr, ours)
    report_path = OUT / "REPORT.md"
    previous = report_path.read_text(encoding="utf8") if report_path.exists() else ""
    previous = previous.partition(loot_weapons.REPORT)[0].rstrip()
    # Validate everything before replacing any published file. Break hard links.
    outputs = {
        OUT / "root/data/weapons/daybreak_damage.json": json.dumps(factors, indent=1) + "\n",
        report_path: previous + "\n\n" + report,
        OUT / "rows.json": json.dumps(out, indent=0) + "\n",
    }
    for path, data in outputs.items():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.with_suffix(".tmp").write_text(data, encoding="utf8")
    for path in outputs:
        path.with_suffix(".tmp").replace(path)
    # rows of ours that must not be packaged
    keep = set(rows)
    dropped = [[r["param"], r["id"]] for r in json.loads((SPECS / "cWeapons.json").read_text())["rows"] if (r["param"], r["id"]) not in keep]
    (OUT / "dropped_rows.json").write_text(json.dumps({"comment": "rows of cWeapons.json that belong to the dropped ELDEN RING weapons", "rows": dropped}) + "\n")
    import collections
    print("kept", len(rows), dict(collections.Counter(p for p, _ in rows)), "dropped", len(dropped), dict(collections.Counter(p for p, _ in dropped)))
    print("models", sorted(models), "icons", sorted(icons))
    moves = OUT / "throw_anims.json"  # written by weapons_player.py; add the ThrowParam rows that need it (final ids: lead)
    if moves.exists():
        doc = json.loads(moves.read_text())
        doc["our_ThrowParam_rows"] = {str(i): doc["defAnimId"][a] for i in ours["ThrowParam"].rows
                                      if (a := str(ours.row("ThrowParam", i)["defAnimId"])) in doc["defAnimId"]}
        doc["row_id_also_in_daybreak"] = [i for i in doc["our_ThrowParam_rows"] if int(i) in db["ThrowParam"].rows]
        moves.write_text(json.dumps(doc, indent=1) + "\n")
    for n in notes:
        print("note", n)
    for p in problems:
        print("PROBLEM", p)
    return sorted(models), problems


if __name__ == "__main__":
    build()
