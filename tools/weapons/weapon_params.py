"""Param stage of tools/weapons/er_weapons.py: ER weapon rows + everything the engine reaches from them.

Roots per weapon:
  * the weapon row (relocated to the recipe id: ER ids collide with Nightreign's own weapons) and its skill row;
  * BehaviorParam_PC rows the engine derives from the TAE's behavior judge ids (none of these ids can be relocated,
    the engine computes them). Found by matching ER's rows against the new sections' TAE:
      3-digit judge J : 100000000 + variation * 1000 + J, for the weapon's variation and its class default
                        (variation // 100 * 100, e.g. 6700 "Light Greatsword - Default").
      4-digit judge J : (J // 1000) * 1e8 + X * 1e5 + J % 1000, X = 0 (shared skill rows, e.g. Moon-and-Fire Stance
                        7150-7182 -> 700000150-700000182, all 25 present) or the class (variation // 100: 3950 ->
                        306300950 Hand-to-Hand skill rows).
  * SpEffects named by the new TAE sections.
Then the PARAMMETA closure (attacks, bullets, SpEffects, VFX ...). A closure row whose id Nightreign already has
is a shared generic row (common SpEffects, generic skill rows, correction graphs): the native row is kept.
"""
import collections
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools/eldenring"))
from archive import regulation  # noqa: E402
from extract_roster import dependency_rows  # noqa: E402
from param_codec import schema_for, Table  # noqa: E402
from soulstruct.containers import Binder  # noqa: E402

KEEP_TABLES = {"BehaviorParam_PC", "AtkParam_Pc", "Bullet", "SpEffectParam", "SpEffectVfxParam", "WepAbsorpPosParam",
               "BulletCreateLimitParam", "AttackElementCorrectParam"}
# Weapon fields Nightreign takes from its own template row instead of ER (menu, upgrade and hero systems).
TEMPLATE_FIELDS = {"reinforceTypeId", "iconId", "sortId", "sortGroupId", "rarity", "swordArtsTableId",
                   "heroMovesetOverrideID", "heroID", "heroBehaviorVariationID", "attachEffectId", "wepType",
                   "materialSetId", "originEquipWep", "sellValue", "rarity", "enableSparringGrounds",
                   "sparringGroundsEventFlagId", "wepmotionOneHandId", "wepmotionBothHandId"}
CATEGORY_FALLBACK = {55: 42, 60: 25, 53: 20, 56: 41, 57: 49, 58: 23, 61: 29, 62: 22}  # DLC class -> closest NR class
SKILL_DONOR = 110


def tae_anims(work, sec):
    """A section's TAE dump (none for skill types without an animation section anywhere, e.g. staffs)."""
    path = work / "tae" / f"a{sec}.json"
    return json.loads(path.read_text(encoding="utf-8-sig")) if path.exists() else []


def judges(work, sections):
    out = set()
    for sec in sections:
        for anim in tae_anims(work, sec):
            for e in anim["events"]:
                j = (e.get("params") or {}).get("Behavior Judge ID")
                if j is not None and str(j).isdigit():
                    out.add(int(j))
    return out


def tae_speffects(work, sections):
    out = set()
    for sec in sections:
        for anim in tae_anims(work, sec):
            for e in anim["events"]:
                for k, v in (e.get("params") or {}).items():
                    if "SpEffect" in k and str(v).isdigit() and int(v) > 0:
                        out.add(int(v))
    return out


OWN_SPEC = ROOT / "extracted/sekiro/roster_specs/cWeapons.json"


class Native:
    """The installed combined regulation, minus the rows this importer installed earlier (cWeapons.json)."""

    def __init__(self):
        self.own = ({(r["param"], r["id"]) for r in json.loads(OWN_SPEC.read_text())["rows"]}
                    if OWN_SPEC.exists() else set())
        self.binder = Binder.from_bytes(regulation(ROOT / "mod", "NR"))
        self.entries = {e.stem: e for e in self.binder.entries}
        self.version = int(self.binder.signature)
        self.tables = {}

    def table(self, name):
        if name not in self.tables:
            self.tables[name] = Table(self.entries[name].data, schema_for(ROOT, "NR", name, self.version))
        return self.tables[name]

    def has(self, name, row_id):
        return row_id in self.table(name).rows and (name, row_id) not in self.own

    def decode(self, name, row_id):
        t = self.table(name)
        return t.schema.decode(t.rows[row_id])


def project(native, table, fields, losses, row_id):
    """ER field values -> the NR schema's same-named fields (prepare_params.py rules)."""
    schema = native.table(table).schema
    values = {}
    for name, value in ((n.split("[")[0], v) for n, v in fields.items()):
        if name.startswith(("unknown", "unk_", "pad", "reserve", "disableParamReserve", "endPadding")):
            continue
        if name not in schema.fields:
            if not isinstance(value, bytes) and value not in (0, -1, 0.0):
                losses.append({"table": table, "id": row_id, "field": name, "value": value})
            continue
        if schema.fields[name].kind == "dummy8" or isinstance(value, (bytes, list, dict)):
            continue
        if (table == "SpEffectParam" and name in ("physicsDiffence", "magicDiffence", "fireDiffence", "thunderDiffence")) \
                or (table == "Bullet" and name in ("staminaDamp", "knockbackDamp")):
            if value != 0:
                losses.append({"table": table, "id": row_id, "field": name, "value": value,
                               "reason": "ER additive field is a multiplier in NR; native neutral kept"})
            continue
        if table == "SpEffectParam" and name == "vitalSpotChangeRate" and value == -1:
            continue
        values[name] = value
    return values


def donor(native, table, preferred):
    rows = native.table(table).rows
    for d in preferred:
        if d in rows:
            return d
    return next(iter(rows))


def stage(work, weapons, src, report):
    p = src.params
    native = Native()
    beh_ids = set(k for k, _ in p.table("BehaviorParam_PC").items())
    nr_weapons = native.table("EquipParamWeapon").rows
    roots, per_weapon = set(), {}
    for w in weapons:
        er = w["_er"]
        var = er["behaviorVariationId"]
        cls = var // 100
        mine = set()
        for v in {var, cls * 100}:
            mine |= {i for i in beh_ids if 100000000 + v * 1000 <= i < 100000000 + v * 1000 + 1000}
        for j in judges(work, w["sections"]):
            if j >= 1000:
                mine |= {i for X in (0, cls) if (i := (j // 1000) * 100000000 + X * 100000 + j % 1000) in beh_ids}
        roots |= {("BehaviorParam_PC", i) for i in mine}
        roots |= {("SpEffectParam", i) for i in tae_speffects(work, w["sections"]) if i in p.table("SpEffectParam").rows}
        roots.add(("EquipParamWeapon", w["source"]))
        per_weapon[w["key"]] = len(mine)
    rows, unresolved = dependency_rows(p, roots)
    spec, kept_native, losses, skipped = [], collections.Counter(), [], collections.Counter()
    for table, source_rows in sorted(rows.items()):
        if table not in KEEP_TABLES:
            skipped[table] += len(source_rows)
            continue
        tab = native.table(table)
        for row_id, row in sorted(source_rows.items()):
            if native.has(table, row_id):
                kept_native[table] += 1
                continue
            values = project(native, table, row["fields"], losses, row_id)
            d = donor(native, table, {"AtkParam_Pc": [200000, 0], "SpEffectParam": [2, 0]}.get(table, [0]))
            spec.append({"param": table, "id": row_id, "copy_from": d, "name": "ER weapon import " + (row["name"] or "")[:60],
                         "set": values})
    # weapons + skills
    nr_rows = {k: native.decode("EquipParamWeapon", k) for k in nr_weapons if native.has("EquipParamWeapon", k)}
    added_skills = set()
    for w in weapons:
        if native.has("EquipParamWeapon", w["id"]):
            raise RuntimeError(f"weapon id {w['id']} already exists in Nightreign")
        er = dict(w["_er"])
        template = native.decode("EquipParamWeapon", w["template"])
        values = {k: v for k, v in project(native, "EquipParamWeapon", er, losses, w["id"]).items()
                  if k not in TEMPLATE_FIELDS}
        fallback = CATEGORY_FALLBACK.get(er["wepmotionCategory"], er["wepmotionCategory"])
        types = collections.Counter(r["wepType"] for r in nr_rows.values() if r["wepmotionCategory"] == fallback)
        values.update({"wepType": types.most_common(1)[0][0], "swordArtsTableId": -1, "heroMovesetOverrideID": 0,
                       "heroID": 0, "heroBehaviorVariationID": -1, "attachEffectId": -1, "rarity": 3,
                       "enableSparringGrounds": 1, "sparringGroundsEventFlagId": 0,
                       "iconId": er["iconId"],  # ER's own icon; texture copied by weapon_icons.py
                       "wepmotionOneHandId": er["wepmotionOneHandId"], "wepmotionBothHandId": er["wepmotionBothHandId"]})
        arts = w["_arts"]
        skill_id = arts and p.fields("EquipParamWeapon", w["source"])["swordArtsParamId"]
        if arts and (native.has("SwordArtsParam", skill_id) or skill_id in added_skills):
            # a base-game skill Nightreign keeps (its own tuning), or one another weapon of this list added already
            values["swordArtsParamId"] = skill_id
        elif arts:
            added_skills.add(skill_id)
            svals = project(native, "SwordArtsParam", arts, losses, skill_id)
            svals.pop("iconId", None)  # ER's DLC skill icons are not in Nightreign's menu textures: donor icon
            svals.update({"swordArtsType": arts["swordArtsTypeNew"], "isGrayOutLeftHand": arts.get("isGrayoutLeftHand", 0),
                          "isGrayOutRightHand": arts.get("isGrayoutRightHand", 0),
                          "isGrayOutBothHand": arts.get("isGrayoutBothHand", 0), "atkParamId": 0,
                          "sparringGroundsWeaponId": w["id"], "enableSparringGrounds": 0})
            spec.append({"param": "SwordArtsParam", "id": skill_id, "copy_from": SKILL_DONOR,
                         "name": f"ER weapon import skill of {w['name']}", "set": svals})
            values["swordArtsParamId"] = skill_id
        spec.append({"param": "EquipParamWeapon", "id": w["id"], "copy_from": w["template"],
                     "name": f"ER weapon import {w['name']}", "set": values})
        # Boss Lab: an item lot that hands the weapon over (common.emevd award event, tools/weapons/lab_award.py)
        lot = w["id"]
        if native.has("ItemLotParam_map", lot):
            raise RuntimeError(f"ItemLotParam_map {lot} already exists")
        spec.append({"param": "ItemLotParam_map", "id": lot, "copy_from": 0, "name": f"Boss Lab: {w['name']}",
                     "set": {"lotItemId01": w["id"], "lotItemCategory01": 2, "lotItemBasePoint01": 1000,
                             "lotItemNum01": 1, "getItemFlagId01": 0}})
    # Boss Lab triggers: `speffect 6699050<i>` -> common.emevd award event (tools/lab/install_lab_warps.py)
    for i, w in enumerate(weapons):
        spec.append({"param": "SpEffectParam", "id": 66990500 + i, "copy_from": 2,
                     "name": f"Boss Lab: give {w['name']}", "set": {"effectEndurance": 1.5, "vfxId": -1}})
    # MHW Great Sword (tools/weapons/weapon_mhw.py)
    sys.path.insert(0, str(Path(__file__).parent))
    import weapon_mhw
    for row in weapon_mhw.all_params():
        if row["param"] != "SpEffectParam" and native.has(row["param"], row["id"]):
            raise RuntimeError(f"MHW weapon row {row['param']} {row['id']} collides with Nightreign")
        spec.append(row)
    for row in spec:
        if any(isinstance(v, float) and v != v for v in row["set"].values()):
            raise RuntimeError(f"NaN in {row['param']} {row['id']}")
        # Nightreign plays SpEffectVfx rows in 8 categories (0-7): the per-category slots are a fixed stack array
        # (RVA 0x499D40), so ELDEN RING's category 8 (Red Bear's Claw transform 20006110) overflowed it and the game
        # fast-failed (stack cookie) the moment the weapon was equipped. Transforms -> NR's transform category 2.
        if row["param"] == "SpEffectVfxParam" and row["set"].get("playCategory", 0) >= 8:
            fixed = 2 if row["set"].get("transformProtectorId", -1) > 0 else 0
            print(f"SpEffectVfx {row['id']}: playCategory {row['set']['playCategory']} -> {fixed} (Nightreign has 0-7)")
            row["set"]["playCategory"] = fixed
    (work / "cWeapons.json").write_text(json.dumps({"rows": spec}, indent=1) + "\n")
    report["params"] = {"rows": collections.Counter(r["param"] for r in spec),
                        "behavior_rows_per_weapon": per_weapon,
                        "kept_native_shared_rows": kept_native, "skipped_tables": skipped,
                        "unmapped_er_fields": collections.Counter(f"{l['table']}.{l['field']}" for l in losses),
                        "closure_unresolved": len(unresolved)}
    print(f"params: {len(spec)} rows -> {work / 'cWeapons.json'} (kept {sum(kept_native.values())} native shared rows)")
