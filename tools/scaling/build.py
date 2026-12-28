"""Normalize final imported NPC rows using native roles and per-source damage corrections.

Engine-owner attack effects cover AtkParam melee, native bullets, and their child
bullets. The impact-host bridge copies the actual source's scaling effects per
strike. No second mod-side day/depth/party multiplier is introduced.
"""
from collections import defaultdict
import copy
import hashlib
import json
import math
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools/poopreign"))
import universal_pools
from scaling import matches, formula

ATTACK_RATES = matches.ATTACK_RATES
MATCH_FILE = ROOT / "data/scaling_matches.txt"
FIGHT_FILE = ROOT / "data/scaling_fights.json"
FORMULA_INPUTS = (ROOT / "data/poopreign/difficulty_ratings.json",
                  ROOT / "data/poopreign/encounter_rework.json",
                  ROOT / "data/poopreign/npc_roles.json")


def read(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def positive(value, name):
    if not isinstance(value, (int, float)) or not math.isfinite(value) or value <= 0:
        raise ValueError(f"Invalid central scaling {name}: {value}")
    return value


def normalize(rows, base_npcs, effects, definitions, config, calibration=None):
    """Pure generator. Always starts from authored rows/frozen base, never installed scaled output."""
    rows = copy.deepcopy(rows)
    by_key = {(r["param"], r["id"]): r for r in rows}
    targets = calibration or {}
    npc_cache = {}
    dependencies = {child for d in definitions.values() for child in
                    [d.get("successor", {}).get("id"), *[c["id"] for c in d.get("companions", [])]] if child}
    def eligible(d):
        if calibration is not None:
            npc = d.get("spawn", {}).get("npc_param")
            return d.get("origin") == "import" and (npc in base_npcs or ("NpcParam", npc) in by_key)
        return d.get("origin") == "import" and not d.get("source_game", "").casefold().startswith("hollow knight") and (
            d.get("spawnable") or d.get("encounter_role") in ("phase", "support", "summon")
            or d.get("id") in dependencies or d.get("id") == "minecraft.impact")
    # Authored aliases share one NPC row. Apply a character override to that NPC
    # even when the alphabetically first identity happens to be an alias.
    npc_overrides = {}
    for id_, d in sorted(definitions.items()):
        npc = d.get("spawn", {}).get("npc_param", 0)
        override = config.get("characters", {}).get(id_, {})
        if eligible(d) and npc > 0 and override:
            shared = npc_overrides.setdefault(npc, {})
            for key, value in override.items():
                if key != "evidence" and key in shared and shared[key] != value:
                    raise ValueError(f"Conflicting character scaling for shared NPC {npc}: {key}")
                shared[key] = value
    def npc_fields(id_, stack=()):
        if id_ in npc_cache:
            return npc_cache[id_]
        if id_ in stack:
            raise ValueError("Cyclic NPC template")
        row = by_key.get(("NpcParam", id_))
        if row is None:
            if id_ not in base_npcs:
                raise ValueError(f"Missing authored/frozen NPC {id_}")
            return dict(base_npcs[id_])
        parent = row.get("copy_from", id_)
        fields = dict(base_npcs.get(id_, {})) if parent == id_ else npc_fields(parent, (*stack, id_))
        return {**fields, **row.get("set", {})}
    # Resolve all original values before mutating any parent template.
    for d in definitions.values():
        id_ = d.get("spawn", {}).get("npc_param", 0)
        if eligible(d) and id_ > 0:
            npc_cache[id_] = npc_fields(id_)
    matched, matchup_report = ({}, {}) if calibration is None else calibrate(
        targets, definitions, npc_cache, effects, config, npc_overrides)
    signatures, records, generated = {}, [], []
    def attack_effect(ratios):
        if ratios not in signatures:
            effect = 97000000 + len(signatures)
            if effect in effects:
                raise ValueError(f"Central scaling effect collision: {effect}")
            signatures[ratios] = effect
            generated.append(dict(param="SpEffectParam", id=effect, copy_from=5255,
                name="Central import attack conversion " + str(len(signatures)),
                set={**dict(zip(ATTACK_RATES, ratios)), "effectEndurance": -1.0, "maxHpRate": 1.0,
                     "soulRate": 1.0, "bGameClearBonus": 0,
                     **{f"vowType{i}": 1 for i in range(16)},
                     **{k: 1 for k in ("effectTargetSelf", "effectTargetFriend", "effectTargetEnemy", "effectTargetPlayer",
                                      "effectTargetAI", "effectTargetLive", "effectTargetGhost")}}))
        return signatures[ratios]

    seen_npcs = set()
    for id_, d in sorted(definitions.items()):
        npc = d.get("spawn", {}).get("npc_param", 0)
        if not eligible(d) or npc <= 0 or npc in seen_npcs:
            continue
        seen_npcs.add(npc)
        original = npc_cache[npc]
        values = {**config["defaults"], **config.get("games", {}).get(d.get("source_game"), {}),
                  **npc_overrides.get(npc, {})}
        role = values.get("role_override", d.get("kind", "enemy"))
        if d.get("encounter_role") in ("support", "summon") or id_ == "minecraft.impact":
            role = "helper" if id_ == "minecraft.impact" else role
        role = role if role in config["roles"] else "helper"
        target = config["roles"][role]["effect"]
        new_rates = effects.get(target, {})
        old_effect = original.get("spEffectID3", -1)
        correction = 7100 <= old_effect <= 7900 and not effects.get(old_effect, {}).get("bGameClearBonus", 0)
        old_rates = effects.get(old_effect, {}) if correction else {}
        preserve = values.get("preserve_inherited_correction", True)
        if not isinstance(preserve, bool):
            raise ValueError("preserve_inherited_correction must be boolean: " + id_)
        template_effects = config.get("template_role_effects", [7700, 7740, 7750])
        # ER source-area conversion is a different contract from the generic
        # 7740 template bonus. Keep genuine source conversion and conditional
        # day/area/party effects; this change removes only template role bonuses.
        keep_inherited = preserve or old_effect not in template_effects
        inherited = old_rates if keep_inherited else {}
        hp_factor = positive(values["hp_multiplier"], "HP multiplier")
        atk_factor = positive(values["attack_multiplier"], "attack multiplier")
        hp_target = values.get("effective_hp", original["hp"] * inherited.get("maxHpRate", 1) * hp_factor)
        kept_hp_rate = 1
        matchup = matched.get(npc)
        if matchup and not matchup["impact_host"]:
            hp_target = matchup["target_hp"]
            kept_hp_rate = matchup["retained_hp_rate"]
            atk_factor = matchup["attack_multiplier"]
            keep_inherited, inherited = False, {}
        hp = max(1, round(positive(hp_target, "effective HP") / positive(
            new_rates.get("maxHpRate", 1) * kept_hp_rate, "permanent HP rate")))
        ratios = tuple(round(positive(inherited.get(k, 1), k) / positive(new_rates.get(k, 1), k) * atk_factor, 9)
                       for k in ATTACK_RATES)
        effect = attack_effect(ratios)
        # Preserve mechanic/status effects and use only genuinely empty slots.
        free = [i for i in range(31, 0, -1) if i != 3 and original.get(f"spEffectID{i}", -1) <= 0]
        if len(free) < (1 if correction else 2):
            raise ValueError(f"{id_}: no empty NPC slots for central scaling")
        changes = dict(hp=hp)
        if matchup and matchup.get("formula", {}).get("poise"):
            changes.update(matchup["formula"]["poise"])
        changes[f"spEffectID{3 if correction else free.pop()}"] = target
        changes[f"spEffectID{free.pop()}"] = effect
        row = by_key.get(("NpcParam", npc))
        if row is None:
            row = dict(param="NpcParam", id=npc, amend_existing=True, set={})
            rows.append(row)
            by_key["NpcParam", npc] = row
        row.setdefault("set", {}).update(changes)
        records.append(dict(registry=id_, npc=npc, role=role, old_effect=old_effect if correction else None,
            role_effect=target, attack_effect=effect, authored_hp=original["hp"], base_hp=hp,
            target_effective_hp=hp_target, preserve_inherited_correction=keep_inherited,
            inherited_hp_rate=old_rates.get("maxHpRate", 1),
            attack_ratios=dict(zip(ATTACK_RATES, ratios)), evidence=values["evidence"],
            **({"matchup": matchup} if matchup else {})))
    if calibration is not None:
        fights, source_combat = calibration[1], calibration[4]
        hazard = 68421000
        if ("NpcParam", hazard) in by_key:
            host = npc_fields(hazard)
            rates = matches.effect_rates(host, effects)
            source, _ = matches.Attacks(source_combat).strength({684210000}, rates)
            slot = next(i for i in range(31, 0, -1) if host.get(f"spEffectID{i}", -1) <= 0)
            for index, (id_, source_hp) in enumerate(sorted(fights["hollow_knight_source_hp"].items())):
                rec = matchup_report[id_]
                npc = 952100000 + index
                if npc in base_npcs or ("NpcParam", npc) in by_key:
                    raise ValueError(f"2D hazard NPC collision: {npc}")
                atk = round(positive(rec["native_damage"], "2D target attack") / positive(source, "2D source attack"), 9)
                rows.append(dict(param="NpcParam", id=npc, copy_from=hazard,
                                 name="Hollow Knight calibrated hazard " + id_,
                                 set={f"spEffectID{slot}": attack_effect((atk,) * len(ATTACK_RATES))}))
                rec.update(applied=True, status="2D_ARENA", source_damage=source, attack_multiplier=atk,
                           hazard_npc=npc, source_fight_hp=source_hp, native_per_source_hp=rec["target_hp"] / source_hp)
    rows += generated
    # Copy only stat-related source effects to the impact host. Mechanics and
    # arbitrary visual/status effects stay on their actual actor.
    contextual = [id_ for id_, f in effects.items() if id_ > 0 and
        (any(f.get(k,1) != 1 for k in ATTACK_RATES) or
         7100 <= id_ <= 7900 or 19300 <= id_ < 19600 or id_ in (610, 620, 4410, 8040))]
    runtime = dict(schema=1, effects=sorted(set(contextual) | set(signatures.values())),
                   records=records, policy_sha256=hashlib.sha256(json.dumps(config,sort_keys=True).encode()).hexdigest(),
                   progression="native effects only; no mod-side progression multiplier")
    if calibration is not None:
        runtime["matchup_inputs"] = {str(path.relative_to(ROOT)).replace("\\", "/"): hashlib.sha256(path.read_bytes()).hexdigest()
                                     for path in (MATCH_FILE, FIGHT_FILE, *FORMULA_INPUTS)}
        runtime["matchups"] = matchup_report
    return rows, runtime


def calibrate(targets, definitions, npcs, effects, config, overrides):
    references, fights, native_npcs, native_combat, source_combat = targets
    phases = matches.phase_targets(fights, references, definitions, native_npcs, native_combat["SpEffectParam"])
    formula_targets, tier_bands = ({}, {})
    if config.get("hp_formula", {}).get("enabled"):
        formula_targets, tier_bands = formula.apply(references, phases, definitions, native_npcs,
            native_combat["SpEffectParam"], read(FORMULA_INPUTS[0])["entries"],
            read(FORMULA_INPUTS[1])["review"]["resolved_choices"], read(FORMULA_INPUTS[2]), config["hp_formula"])
        formula.allocate(formula_targets, phases, fights, definitions, npcs, effects)
        formula.follow_parents(formula_targets, config["hp_formula"])
        # One NPC cannot have different HP for a phase body and a single-phase
        # encounter alias. The complete source pool contract owns that row.
        shared = defaultdict(list)
        for key in references:
            if definitions.get(key, {}).get("spawn"):
                shared[definitions[key]["spawn"]["npc_param"]].append(key)
        for keys in shared.values():
            canonical = min(keys, key=lambda k: (k not in phases, k.startswith("encounter."), k))
            for key in keys:
                if key != canonical:
                    old_hp = formula_targets[key].get("old_hp")
                    formula_targets[key] = {**copy.deepcopy(formula_targets[canonical]),
                                            "old_hp": old_hp, "shared_npc_owner": canonical}
    phase_npcs = {definitions[k]["spawn"]["npc_param"]: v for k, v in phases.items()
                  if definitions.get(k, {}).get("spawn")}
    native_attacks, source_attacks = matches.Attacks(native_combat), matches.Attacks(source_combat)
    minecraft_roster = read(ROOT / "data/minecraft_roster.json")["mobs"]
    impact_npc = definitions.get("minecraft.impact", {}).get("spawn", {}).get("npc_param")
    impact_variation = npcs.get(impact_npc, {}).get("behaviorVariationId", -1)
    by_npc, report = {}, {}
    for id_, reference in references.items():
        d = definitions.get(id_, {})
        npc = d.get("spawn", {}).get("npc_param")
        native = native_npcs[reference["npc"]]
        rates = matches.effect_rates(native, native_combat["SpEffectParam"], reference=True)
        target_damage, reference_attacks = native_attacks.strength(native_attacks.ids(native["behaviorVariationId"]), rates)
        phase = phases.get(id_) or phase_npcs.get(npc) or {}
        target_hp = overrides.get(npc, config.get("characters", {}).get(id_, {})).get(
            "effective_hp", phase.get("hp", native["hp"] * rates["maxHpRate"]))
        fm = formula_targets.get(id_, {})
        if "hp" in fm:
            target_hp = fm["hp"]
            if phase or fm.get("composition"):
                phase = {**phase, "hp": target_hp, "fight": fm.get("composition", phase.get("fight", id_)),
                         "fight_hp": fm["fight_hp"], "health_reference": "tier/progression fight budget"}
        if fm:
            fm["new_hp"] = target_hp
            fm["ratio"] = target_hp / fm["old_hp"] if fm.get("old_hp") else None
            fm["review"] = bool(fm["ratio"] and (fm["ratio"] > 2 or fm["ratio"] < .5))
        if id_ == "minecraft.impact" and npc in npcs:
            target_hp = npcs[npc]["hp"]
        rec = dict(**reference, target_hp=round(target_hp, 3), native_damage=target_damage,
                   native_attack_rows=reference_attacks, phase=phase,
                   applied=npc in npcs, display_name=d.get("display_name", id_),
                   status=d.get("status", "PROSPECTIVE"))
        if fm:
            rec["formula"] = fm
            rec["tier_band"] = tier_bands.get(fm["tier"], {})
        report[id_] = rec
        if npc not in npcs:
            continue
        original = npcs[npc]
        correction = original.get("spEffectID3", -1)
        if not 7100 <= correction <= 7900 or effects.get(correction, {}).get("bGameClearBonus"):
            correction = -1
        retained = matches.effect_rates(original, effects, exclude=(correction,))
        source_damage, attack_rows, hits = matches.source_damage(
            source_attacks, original, d, retained, read, minecraft_roster, impact_variation)
        noncombat = id_ in fights.get("noncombat", [])
        atk = overrides.get(npc, {}).get("attack_multiplier", 1)
        if "attack_multiplier" not in overrides.get(npc, {}) and target_damage and source_damage and not noncombat:
            atk = target_damage / source_damage
        rec.update(source_damage=source_damage, source_attack_rows=attack_rows, calibrated_hits=hits,
                   attack_multiplier=round(atk, 9), retained_hp_rate=retained["maxHpRate"],
                   impact_host=id_ in ("minecraft.impact", "minecraft.impact_ror2"), independent_damage=not noncombat)
        previous = by_npc.get(npc)
        if previous and any(previous[k] != rec[k] for k in ("target_hp", "attack_multiplier", "impact_host")):
            raise ValueError(f"Conflicting vanilla matchups for shared NPC {npc}: {previous['display_name']} / {id_}")
        by_npc.setdefault(npc, rec)
    return by_npc, report


def table(path):
    return {r["id"]: r["fields"] for r in read(path)["rows"]}


def generate(rows, base_npcs, frozen_combat):
    native_path = ROOT / "extracted/nightreign/params"
    native_npcs = table(native_path / "NpcParam.json")
    native_combat = {name: table(native_path / (name + ".json")) for name in matches.COMBAT_TABLES}
    source_combat = matches.combat_tables(frozen_combat, rows)
    definitions = universal_pools.definitions()
    fights = read(FIGHT_FILE)
    for id_, npc in fights["archived_automaton_npcs"].items():
        definitions.setdefault(id_, dict(id=id_, origin="import", source_game="HELLDIVERS 2", status="ARCHIVED",
                                         display_name=id_.split(".")[-1].replace("_", " ").title(),
                                         kind="enemy", spawn=dict(npc_param=npc)))
    names = {entry["ID"]: entry["Name"] for entry in read(ROOT / "tools/smithbox/Assets/Aliases/NR/Characters.json")}
    calibration = (matches.load_matches(MATCH_FILE, definitions, names), fights, native_npcs,
                   native_combat, source_combat)
    return normalize(rows, base_npcs, source_combat["SpEffectParam"], definitions,
                     read(ROOT / "data/scaling.json"), calibration)
