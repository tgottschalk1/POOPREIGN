"""Measured balance for the DARK SOULS II roster, on Nightreign's own effective scale.

    tools/.venv/Scripts/python.exe tools/ds2/ds2_balance.py            -> logs/ds2_balance/report.json + stdout
    tools/.venv/Scripts/python.exe tools/ds2/ds2_balance.py --export   -> also writes data/ds2_balance.json

Inputs, all measured from the owner's own installs, nothing invented:
  * `logs/nr_params/NpcParam.json`        every native Nightreign NpcParam row (NrTool param-json NpcParam)
  * `extracted/nightreign/params/SpEffectParam.json`   the tier / party / day scaling rows
  * `data/poopreign/npc_roles.json`       which native rows are nightlords / night bosses / field bosses / POI enemies
  * `extracted/ds2/params/EnemyParam.json`             DS2 hitPoint / stunMaxValue / damageAdjustRate
  * `data/ds2_roster.json`                what is imported, as what, and who fights beside whom

## The thing that makes authored HP meaningless on its own

Nightreign does not fight you with `NpcParam.hp`. Every native row carries a difficulty TIER in `spEffectID3` and
the same id in `multiPlayCorrectionParamId`; `SpEffectParam.maxHpRate` of that row multiplies max HP and
`physicsAttackPowerRate` multiplies damage. The tier also decides CO-OP scaling, through
`MultiPlayCorrectionParam.client1SpEffectId / client2SpEffectId`. Measured:

    tier  maxHpRate  atkRate   2 players   3 players   used by
    7700   1.00       1.00      -           -          unscaled
    7730   1.47       1.33      x1.1        x1.2       ordinary POI enemies
    7740   1.58       1.50      x1.1        x1.2       field trash - the Troll, i.e. the import donor
    7743   1.88       1.90      x1.3        x1.6       field bosses
    7755   1.83       1.75      x2.0        x3.0       night bosses
    7756   2.70       2.80      x2.0        x3.0       night bosses (the harder half)
    7767   3.54       3.36      x2.0        x3.0       nightlords

Every imported character is a `copy_from` clone of NpcParam 46000000 (the Troll) and the importer never writes those
fields, so until now **every DS2 and DS3 import, boss or trash, fought at the Troll's field tier**: x1.58 HP, x1.5
attack, and +10 % / +20 % HP in co-op where a native boss gets +100 % / +200 %. That is also the long-unexplained
"~x1.58 Nightreign spawn scaling" in IMPORT_TEST_RESULTS.md (Pursuer 5740 -> 9069 = 5740 x 1.58 exactly).

This module therefore works in EFFECTIVE HP (authored x the tier's maxHpRate), assigns each encounter the tier that
matches its role, and solves `hp_scale` so the effective total lands on the native effective band for that role.

## What is measured and what is a design choice

Measured: every rate above, every native band below, every DS2 source stat.
Chosen (and reversible per variant from data/ds2_roster.json): which tier each encounter belongs to, and that the
weakest DS2 boss encounter should feel like a median native night boss while the hardest feels like a nightlord.
NOT measured anywhere: the player's damage per hit. This file therefore never states a hits-to-kill number; it
states which native fight each encounter is equivalent to in HP, which is a claim the data supports.
"""
import json
import statistics
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from ds2_common import ROOT, params, read_json, write_json  # noqa: E402

NATIVE_NPC = ROOT / "logs/nr_params/NpcParam.json"
NATIVE_SP = ROOT / "extracted/nightreign/params/SpEffectParam.json"
ROLES = ROOT / "data/poopreign/npc_roles.json"
NAMES = ROOT / "tools/smithbox/Assets/PARAM/NR/Param Row Names/English/NpcParam.json"
OUT = ROOT / "logs/ds2_balance"

# Tier chosen per role. Members of one encounter share the lead's tier so the whole fight scales together with party
# size; what keeps a summon from being a second boss is its share of the encounter HP budget, not a weaker tier.
TIER = {"boss": 7755, "enemy": 7730}
# Native effective-HP anchors the DS2 boss band is stretched between (recomputed below, not hard-coded values).
BAND_FLOOR = ("night_boss", "median")   # the weakest DS2 boss encounter ~ a median native night boss
BAND_CEILING = ("nightlord", "median")  # the hardest ~ a median native nightlord
ENEMY_FLOOR = ("poi_enemy", "median")
ENEMY_CEILING = ("poi_enemy", "p75")
# Smithbox names that mark a row as not a comparable fight: helpers, parts, duplicated phase bodies, and the
# Everdark ranks (a harder re-run of the same nightlord, not a second nightlord).
EXCLUDE_NAME = ("helper", "part", "summon", "clone", "raid", "prelude", "unused", "test", "dummy", "invisible",
                "controller", "everdark", "random encounter", "add")


def native_names():
    if not NAMES.exists():
        return {}
    raw = json.loads(NAMES.read_text(encoding="utf-8-sig"))
    out = {}
    for row in raw.get("Entries", []):
        names = [n for n in (row.get("Entries") or []) if n]
        if names:
            out[int(row["ID"])] = names[0]
    return out


def tiers():
    sp = {r["id"]: r["fields"] for r in read_json(NATIVE_SP)["rows"]}
    return {i: {"hp": f.get("maxHpRate", 1), "attack": f.get("physicsAttackPowerRate", 1)} for i, f in sp.items()}


def native_bands():
    """Effective-HP and poise bands per role, over rows that are actually comparable fights.

    Excluded, with counts reported: rows wired to no difficulty axis at all (spEffectID3 and
    multiPlayCorrectionParamId both 0 - never spawned by the live expedition system), rows whose Smithbox name marks
    them a helper / part / phase duplicate / Everdark rank, repeated statblocks, and poi_enemy rows that are really a
    boss body filed under the catch-all group."""
    rows = {r["id"]: r["fields"] for r in read_json(NATIVE_NPC)["rows"]}
    roles, rate, names = read_json(ROLES), tiers(), native_names()
    boss_bodies = {rows[int(i)].get("behaviorVariationId") for g in ("nightlord", "night_boss", "field_boss")
                   for i in (roles.get(g) or {}) if int(i) in rows}
    out, dropped = {}, {}
    for role, members in roles.items():
        if not isinstance(members, dict):
            continue
        kept, seen, why = [], set(), {"unwired": 0, "name": 0, "duplicate": 0, "boss_body_in_poi": 0, "no_hp": 0}
        for sid in members:
            row = rows.get(int(sid))
            if not row or not row.get("hp"):
                why["no_hp"] += 1
                continue
            tier = row.get("spEffectID3", 0) or 0
            if not tier and not row.get("multiPlayCorrectionParamId", 0):
                why["unwired"] += 1
                continue
            name = names.get(int(sid), "")
            if any(x in name.lower() for x in EXCLUDE_NAME):
                why["name"] += 1
                continue
            key = (row.get("behaviorVariationId"), row["hp"], row.get("superArmorDurability"), tier)
            if key in seen:
                why["duplicate"] += 1
                continue
            if role == "poi_enemy" and row.get("behaviorVariationId") in boss_bodies:
                why["boss_body_in_poi"] += 1
                continue
            seen.add(key)
            kept.append({"npc": int(sid), "name": name, "hp": row["hp"], "poise": row.get("superArmorDurability", 0),
                         "tier": tier, "rate": rate.get(tier, {}).get("hp", 1),
                         "effective_hp": round(row["hp"] * rate.get(tier, {}).get("hp", 1))})
        dropped[role] = why
        out[role] = {"n": len(kept), "effective_hp": band([m["effective_hp"] for m in kept]),
                     "authored_hp": band([m["hp"] for m in kept]), "poise": band([m["poise"] for m in kept]),
                     "tiers": dict(sorted({m["tier"]: sum(1 for x in kept if x["tier"] == m["tier"]) for m in kept}.items())),
                     "members": sorted(kept, key=lambda m: m["effective_hp"])}
    return out, dropped


def band(values):
    values = sorted(values)
    if not values:
        return {}
    return {"min": values[0], "p25": values[len(values) // 4], "median": round(statistics.median(values)),
            "p75": values[3 * len(values) // 4], "max": values[-1]}


def poise_for(e):
    """Nightreign poise, from the DS2 stun pool, on the native scale measured in `native`.

    DS2 writes 'cannot be stunned' as a sentinel stunMaxValue (21978 with staminaPoint 100000000). The old import
    multiplied it by 1.5 and shipped 32967; the real native ceiling is a nightlord's. Sentinel bosses are pinned to
    that ceiling, ordinary DS2 values are mapped linearly onto the native boss range, and the flat 400 floor for
    every large actor is gone."""
    ceiling = e["_poise_scale"]["boss_max"]
    kind = "boss" if e["kind"] == "boss" and not e["companion"] else "miniboss" if e["kind"] in ("boss", "miniboss") else "enemy"
    share = {"boss": 1.0, "miniboss": 0.7, "enemy": 0.5}[kind]
    stun = e["source_poise"]
    if stun >= 10000:
        return round(ceiling * share)
    lo_in, hi_in = 176, 550
    lo_out, hi_out = e["_poise_scale"]["boss_median"], ceiling
    if stun >= 2000:  # high but not a sentinel (the Ogres' 4400, the phantoms')
        return round(hi_out * share * 0.8)
    value = lo_out + (stun - lo_in) * (hi_out - lo_out) / max(1, hi_in - lo_in)
    return int(max(round(e["_poise_scale"]["enemy_median"]), min(round(ceiling), round(value * share))))


def summon_ids(block):
    """Registry ids out of a roster attack_effects block. The only one in the roster is on the MODEL (c5040) and is a
    list of {kind, at, ids, count, max} dicts, not a dict of {summons: [...]}."""
    out = []
    entries = block if isinstance(block, list) else [block]
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        for s in (entry.get("ids") or entry.get("summons") or []):
            out.append(s if isinstance(s, str) else s.get("id") or s.get("registry"))
    return out


def build_encounters(roster, by_id):
    """One entry per fight: the lead plus roster companions, phase summons and attack-effect summons.

    Members carry a COUNT: the Burnt Ivory King lists two Charred Loyce Knights, so the fight is three actors and the
    HP budget must be split three ways, not two. The Looking Glass Knight's two mirror phantoms come from a
    model-level attack_effects block (max 2) and belong to his budget rather than the standalone enemy band."""
    member_of, encounters = {}, []
    for m in roster["models"]:
        for block in (m.get("attack_effects") or {}).values():
            pass  # model-level blocks are attached to their variants below
        for v in m["variants"]:
            extra = []
            for c in (v.get("boss_overrides") or {}).get("companions", []) or v.get("companions", []) or []:
                extra.append(c if isinstance(c, str) else c.get("id") or c.get("registry"))
            for p in v.get("phases", []) or []:
                for s in p.get("summons", []) or []:
                    extra.append(s if isinstance(s, str) else s.get("id") or s.get("registry"))
            for block in list((v.get("attack_effects") or {}).values()) + list((m.get("attack_effects") or {}).values()):
                extra.extend(summon_ids(block))
            if v["id"] in by_id and (v.get("kind") == "boss" or extra):
                counts = {}
                for x in [v["id"]] + [y for y in extra if y in by_id]:
                    counts[x] = counts.get(x, 0) + 1
                counts[v["id"]] = 1
                encounters.append({"lead": v["id"], "members": list(counts), "counts": counts})
    for enc in encounters:
        for member in enc["members"][1:]:
            member_of[member] = enc["lead"]
    encounters = [e for e in encounters if e["lead"] not in member_of]
    seen = set()
    for enc in encounters:
        enc["members"] = [x for x in enc["members"] if x not in seen or x == enc["lead"]]
        enc["counts"] = {k: v for k, v in enc["counts"].items() if k in enc["members"]}
        seen.update(enc["members"])
    return encounters


def assign(encounters, by_id, native, rate):
    """Place each encounter's EFFECTIVE total on the native band for its role, then solve hp_scale for its tier."""
    floor = native[BAND_FLOOR[0]]["effective_hp"][BAND_FLOOR[1]]
    ceiling = native[BAND_CEILING[0]]["effective_hp"][BAND_CEILING[1]]
    # the DS2 total is what the party must chew through: every spawned copy counts
    totals = {e["lead"]: sum(by_id[m]["source_hp"] * e["counts"][m] for m in e["members"]) for e in encounters}
    lo, hi = min(totals.values()), max(totals.values())
    placed = set()
    for enc in encounters:
        total = totals[enc["lead"]]
        tier = TIER["boss"]
        target = floor + (total - lo) * (ceiling - floor) / max(1, hi - lo)
        enc.update(ds2_total_hp=total, actors=sum(enc["counts"].values()), tier=tier,
                   tier_hp_rate=rate[tier]["hp"], tier_attack_rate=rate[tier]["attack"],
                   target_effective_hp=round(target), target_authored_hp=round(target / rate[tier]["hp"]))
        for member in enc["members"]:
            e = by_id[member]
            share = e["source_hp"] / total  # per copy: the budget already counts every copy in `total`
            e["tier"] = tier
            e["target_effective_hp"] = round(target * share)
            e["target_hp"] = round(target * share / rate[tier]["hp"])
            e["hp_scale"] = round(e["target_hp"] / e["source_hp"], 4)
            e["encounter"] = enc["lead"]
            placed.add(member)
    rest = [e for e in by_id.values() if e["id"] not in placed]
    if rest:
        e_lo = native[ENEMY_FLOOR[0]]["effective_hp"][ENEMY_FLOOR[1]]
        e_hi = native[ENEMY_CEILING[0]]["effective_hp"][ENEMY_CEILING[1]]
        lo_s, hi_s = min(x["source_hp"] for x in rest), max(x["source_hp"] for x in rest)
        tier = TIER["enemy"]
        for e in rest:
            t = e_lo + (e["source_hp"] - lo_s) * (e_hi - e_lo) / max(1, hi_s - lo_s)
            e.update(tier=tier, encounter=None, target_effective_hp=round(t),
                     target_hp=round(t / rate[tier]["hp"]))
            e["hp_scale"] = round(e["target_hp"] / e["source_hp"], 4)


def scenarios(encounters, native, rate):
    """Effective encounter HP per party size and day, beside the native fight each encounter is placed against.

    ASSUMPTIONS, stated because they are not all verified:
      * the party SpEffect (MultiPlayCorrectionParam.client1/2SpEffectId) multiplies the tier rate rather than
        replacing it. Replacement cannot be right - it would make a 7740 enemy WEAKER in co-op (1.1 against a solo
        1.58) - but the engine behaviour has not been observed. One in-game HP reading with two players settles it.
      * Deep of Night (chaosMatchingCorrectParamId) is left out: it is a further x1.30-x1.72 on top of everything.
      * there is NO enemy-side Nightreign-level axis. Nothing in NpcParam or any scaling table keys enemy HP or
        damage to the Nightfarer's level; difficulty tracks day, party size and depth only. Hit counts therefore fall
        with level purely because the player's own damage rises - exactly as they do for Nightreign's own bosses,
        which is the whole point of placing these encounters on the native band.
      * no player damage-per-hit is assumed anywhere, so no hits-to-kill number is stated. What the data supports is
        the equivalence: this encounter is worth as many hits as that native fight.
    """
    party = {1: 1.0, 2: 2.0, 3: 3.0}          # from MultiPlayCorrectionParam 7755 -> 7855 / 7955 maxHpRate
    party_trash = {1: 1.0, 2: 1.1, 3: 1.2}    # 7730 -> 7830 / 7930
    day = {1: 1.0, 2: 1.2}                    # day2SpEffectID 7450 maxHpRate
    out = []
    for enc in encounters:
        multipliers = party if enc["tier"] >= 7743 else party_trash
        out.append({"encounter": enc["lead"], "tier": enc["tier"],
                    "effective_hp": {f"{n}p_day{d}": round(enc["target_effective_hp"] * multipliers[n] * day[d])
                                     for n in (1, 2, 3) for d in (1, 2)},
                    "attack_rate": rate[enc["tier"]]["attack"]})
    for role in ("night_boss", "nightlord", "field_boss"):
        members = native[role]["members"]
        if not members:
            continue
        m = members[len(members) // 2]
        multipliers = party if m["tier"] >= 7743 else party_trash
        out.append({"encounter": f"NATIVE {role}: {m['name'] or m['npc']}", "tier": m["tier"],
                    "effective_hp": {f"{n}p_day{d}": round(m["effective_hp"] * multipliers[n] * day[d])
                                     for n in (1, 2, 3) for d in (1, 2)},
                    "attack_rate": rate.get(m["tier"], {}).get("attack")})
    return out


def tier_fields(tier):
    """The whole set of NpcParam difficulty fields native rows of this tier carry, taken as the modal value.

    Measured rather than derived from a formula: for every native row with spEffectID3 == tier, the most common
    multiPlayCorrectionParamId (party size), chaosMatchingCorrectParamId (Deep of Night) and day2SpEffectID (day 2).
    e.g. 7755 -> 7755 / 7755 / 7450; 7730 -> 7730 / 7730 / 7430."""
    import collections
    rows = {r["id"]: r["fields"] for r in read_json(NATIVE_NPC)["rows"]}
    counts = {f: collections.Counter() for f in ("multiPlayCorrectionParamId", "chaosMatchingCorrectParamId", "day2SpEffectID")}
    for f in rows.values():
        if f.get("spEffectID3", 0) == tier:
            for name, c in counts.items():
                c[f.get(name, 0)] += 1
    out = {"spEffectID3": tier}
    for name, c in counts.items():
        value = next((v for v, _ in c.most_common() if v), 0)
        if value:
            out[name] = value
    return out


def party_scaling(rate, tier):
    """The co-op HP multipliers the tier brings with it (MultiPlayCorrectionParam client1 / client2)."""
    import subprocess
    import os
    import re
    exe = ROOT / "tools/NrTool/bin/out/NrTool.exe"
    if not exe.exists():
        return {}
    out = subprocess.run([str(exe), "param-dump", "MultiPlayCorrectionParam", str(tier)],
                         capture_output=True, text=True, env={**os.environ}).stdout
    ids = {m.group(1): int(m.group(2)) for m in re.finditer(r"(client\dSpEffectId) = (-?\d+)", out)}
    sp = {r["id"]: r["fields"] for r in read_json(NATIVE_SP)["rows"]}
    return {k: sp.get(v, {}).get("maxHpRate") for k, v in sorted(ids.items()) if v > 0}


def main(export):
    OUT.mkdir(parents=True, exist_ok=True)
    rate = tiers()
    native, dropped = native_bands()
    enemies = params("EnemyParam")
    roster = read_json(ROOT / "data/ds2_roster.json")
    companions, summons = set(), set()
    for m in roster["models"]:
        for v in m["variants"]:
            for c in (v.get("boss_overrides") or {}).get("companions", []) or v.get("companions", []) or []:
                companions.add(c if isinstance(c, str) else c.get("id") or c.get("registry"))
            for p in v.get("phases", []) or []:
                for s in p.get("summons", []) or []:
                    summons.add(s if isinstance(s, str) else s.get("id") or s.get("registry"))
    poise_scale = {"boss_max": native["nightlord"]["poise"]["max"],
                   "boss_median": native["night_boss"]["poise"]["median"],
                   "enemy_median": native["poi_enemy"]["poise"]["median"]}
    entries = []
    for m in roster["models"]:
        for v in m["variants"]:
            e = enemies.get(v["npc"])
            if not e:
                continue
            entries.append({"id": v["id"], "chr": m["chr"], "dst": m["dst"], "npc": v["npc"],
                            "kind": v.get("kind"), "size": m.get("size"),
                            "source_hp": e["hitPoint"], "source_poise": e.get("stunMaxValue", 0),
                            "poise_sentinel": e.get("stunMaxValue", 0) >= 10000,
                            "damage_adjust": e.get("damageAdjustRate", 1),
                            "companion": v["id"] in companions, "summon": v["id"] in summons,
                            "_poise_scale": poise_scale})
    entries.sort(key=lambda x: -x["source_hp"])
    by_id = {e["id"]: e for e in entries}
    encounters = build_encounters(roster, by_id)
    assign(encounters, by_id, native, rate)
    for e in entries:
        e["poise"] = poise_for(e)
        e.pop("_poise_scale")
    report = {
        "comment": __doc__.splitlines()[0],
        "native": {r: {k: v for k, v in d.items() if k != "members"} for r, d in native.items()},
        "native_excluded": dropped,
        "native_comparators": {r: d["members"][len(d["members"]) // 2] for r, d in native.items() if d["members"]},
        "tiers": {str(t): {**rate[t], "party": party_scaling(rate, t), "npc_fields": tier_fields(t)}
                  for t in sorted(set(TIER.values()))},
        "band": {"boss_effective": [native[BAND_FLOOR[0]]["effective_hp"][BAND_FLOOR[1]],
                                    native[BAND_CEILING[0]]["effective_hp"][BAND_CEILING[1]]],
                 "enemy_effective": [native[ENEMY_FLOOR[0]]["effective_hp"][ENEMY_FLOOR[1]],
                                     native[ENEMY_CEILING[0]]["effective_hp"][ENEMY_CEILING[1]]]},
        "scenarios": scenarios(encounters, native, rate),
        "encounters": encounters, "ds2": entries,
        "overrides": {e["id"]: {"hp_scale": e["hp_scale"], "poise": e["poise"], "tier": e["tier"]} for e in entries},
    }
    write_json(OUT / "report.json", report)
    for role, d in native.items():
        print(f"{role:12s} n={d['n']:4d} effective hp {d['effective_hp']} poise {d['poise']} tiers {d['tiers']}")
    print(f"\nboss band (effective) {report['band']['boss_effective']}  enemy band {report['band']['enemy_effective']}")
    print(f"tiers {json.dumps(report['tiers'])}\n")
    for enc in sorted(encounters, key=lambda e: -e["ds2_total_hp"]):
        print(f"encounter {enc['lead']:30s} ds2 {enc['ds2_total_hp']:6d} -> authored {enc['target_authored_hp']:5d} "
              f"= effective {enc['target_effective_hp']:6d} (tier {enc['tier']}, {enc['actors']} actor(s): "
              f"{', '.join(f'{k} x{v}' if v > 1 else k for k, v in enc['counts'].items())})")
    print()
    for e in entries:
        flag = "companion" if e["companion"] else "summon" if e["summon"] else e["kind"]
        print(f"{e['id']:32s} {flag:10s} src {e['source_hp']:6d} -> {e['target_hp']:5d} (x{e['hp_scale']}) "
              f"eff {e['target_effective_hp']:6d} tier {e['tier']} poise {e['source_poise']:6d}"
              f"{'*' if e['poise_sentinel'] else ' '} -> {e['poise']:4d}")
    if export:
        write_json(ROOT / "data/ds2_balance.json", report)
    return report


if __name__ == "__main__":
    main("--export" in sys.argv[1:])
