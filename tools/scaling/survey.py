"""Audit local scaling data and summarize the DLL's read-only effect survey.

No game launch, param writes, or installation. Reports go under ignored extracted/.
"""
import argparse
from collections import Counter, defaultdict
import hashlib
import json
import math
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RATES = ("maxHpRate", "physicsAttackPowerRate", "magicAttackPowerRate",
         "fireAttackPowerRate", "thunderAttackPowerRate", "darkAttackPowerRate",
         "staminaAttackRate")


def read(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def rows(path):
    return {r["id"]: r["fields"] for r in read(path)["rows"]}


def static_effects(npc):
    return sorted({v for k, v in npc.items() if k.lower().startswith("speffectid")
                   and isinstance(v, int) and v > 0})


def watched(effect):
    return 7100 <= effect <= 7900 or 19300 <= effect < 19600 or effect in (610, 620, 4410, 8040)


def rates(effects, table):
    """Nominal products, not proof of engine stacking/priority behavior."""
    return {k: math.prod(table[e].get(k, 1) for e in effects if e in table) for k in RATES}


def provenance(paths):
    return {str(p.relative_to(ROOT) if p.is_relative_to(ROOT) else p):
            hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}


def imported_definitions(root):
    catalog_path = root / "data/enemies.json"
    catalog = {d["id"]: d for d in read(catalog_path)["entries"]} if catalog_path.exists() else {}
    for boss in sorted(root.glob("bosses/*/*/boss.json")):
        try:
            d = read(boss)
        except json.JSONDecodeError:
            continue  # registry templates are not valid boss definitions
        d.update(catalog.get(d.get("id"), {}))
        if d.get("origin") == "import":
            yield d


def static_audit(root=ROOT):
    path = root / "extracted/nightreign/params"
    npcs, effects = rows(path / "NpcParam.json"), rows(path / "SpEffectParam.json")
    references = defaultdict(list)
    for npc, fields in npcs.items():
        for effect in static_effects(fields):
            if watched(effect):
                references[effect].append(npc)
    families = [{"id": e, "rates": {k: f.get(k, 1) for k in RATES},
                 "game_clear_bonus": bool(f.get("bGameClearBonus", 0)),
                 "npc_reference_count": len(references[e]), "npc_examples": references[e][:8]}
                for e, f in sorted(effects.items()) if watched(e)]
    crossovers = []
    source = root / "extracted/ds3/params"
    if (source / "NpcParam.json").exists() and (source / "SpEffectParam.json").exists():
        ds_npcs, ds_effects = rows(source / "NpcParam.json"), rows(source / "SpEffectParam.json")
        for name, ds_id, nr_id in (("Nameless King", 501000, 79000000),
                                   ("King of the Storm", 503000, 79100000),
                                   ("Dancer of the Boreal Valley", 527000, 79200000)):
            if ds_id not in ds_npcs or nr_id not in npcs:
                continue
            ds, nr = ds_npcs[ds_id], npcs[nr_id]
            ds_ids, nr_ids = static_effects(ds), static_effects(nr)
            ds_hp = ds["hp"] * rates(ds_ids, ds_effects)["maxHpRate"]
            nr_hp = nr["hp"] * rates(nr_ids, effects)["maxHpRate"]
            crossovers.append(dict(name=name, source_npc=ds_id, native_npc=nr_id,
                source_base_hp=ds["hp"], native_base_hp=nr["hp"],
                source_static_rates=rates(ds_ids, ds_effects), native_static_rates=rates(nr_ids, effects),
                source_nominal_hp=ds_hp, native_nominal_hp=nr_hp,
                native_base_per_source_effective_hp=nr["hp"] / ds_hp,
                native_per_source_effective_hp=nr_hp / ds_hp,
                evidence="M: row fields; D: products/ratios, before runtime context; DS3 source row only, placement not verified"))
        # These characters preserve attack suffixes across their model-ID remap.
        # Keep these as candidate pairs: matching IDs alone cannot prove a TAE/Bullet uses the same hit.
        if (source / "AtkParam_Npc.json").exists() and (path / "AtkParam_Npc.json").exists():
            ds_atks, nr_atks = rows(source / "AtkParam_Npc.json"), rows(path / "AtkParam_Npc.json")
            for crossover in crossovers:
                ds_model = crossover["source_npc"] // 100
                nr_model = crossover["native_npc"] // 10000
                candidates = []
                for atk_id, fields in sorted(ds_atks.items()):
                    if atk_id // 1000 != ds_model:
                        continue
                    target = nr_model * 1000 + atk_id % 1000
                    if target not in nr_atks:
                        continue
                    a = {k.lower(): v for k, v in fields.items()}
                    b = {k.lower(): v for k, v in nr_atks[target].items()}
                    channels = {}
                    for field in ("atkphys", "atkmag", "atkfire", "atkthun", "atkdark", "atkstam"):
                        before, after = a.get(field, 0), b.get(field, 0)
                        if before or after:
                            channels[field] = dict(source=before, native=after,
                                base_ratio=after / before if before else None)
                    if channels:
                        candidates.append(dict(source_id=atk_id, native_id=target, channels=channels))
                crossover["attack_candidates_by_suffix"] = candidates
    imports = []
    installed = root / "extracted/nightreign/installed_params/NpcParam.json"
    if installed.exists():
        installed_npcs = rows(installed)
        for d in imported_definitions(root):
            if not d.get("spawnable"):
                continue
            npc = d.get("spawn", {}).get("npc_param")
            if npc not in installed_npcs:
                continue
            f = installed_npcs[npc]
            ids = static_effects(f)
            imports.append(dict(registry=d["id"], npc=npc, hp=f.get("hp"),
                watched_declared=[e for e in ids if watched(e)], nominal_static_rates=rates(ids, effects)))
    return dict(schema=1, note="Static NPC references are not evidence of runtime day/area/party application. "
                "Dump may contain imported rows; no family is a global role/progression contract.",
                effects=families, ds3_crossovers=crossovers, imports=imports)


def phase_from_flags(context):
    f = context.get("flags", {})
    # Describe flags, not an assertion that this loaded/preloaded actor is in the active arena.
    for phase, ids in (("decision", (7512,)), ("day3", (7510, 7507)), ("night2", (7509,)),
                       ("day2", (7505, 7502)), ("night1", (7504,)), ("day1", (7500,))):
        if any(f.get(str(i)) is True for i in ids):
            return phase
    return "unknown"


def summarize(records, npcs, effects, imported_npcs=()):
    groups = {}
    failures, missing, actors, unknown_effects = 0, Counter(), 0, Counter()
    sessions, sweeps = {}, {}
    session = 0
    for r in records:
        if r.get("type") == "session":
            session += 1
            sessions[session] = r
            continue
        if r.get("type") == "sweep":
            sweeps[session, r["sequence"]] = r
            continue
        if r.get("type") != "actor":
            continue
        actors += 1
        if r.get("effects") is None:
            failures += 1
            continue
        npc = r["npc"]
        if npc in imported_npcs or r.get("native_registry"):
            continue
        if npc not in npcs:
            missing[npc] += 1
            continue
        sweep = sweeps.get((session, r.get("sequence")), {})
        context = r.get("context", sweep.get("context", {}))
        declared = set(static_effects(npcs[npc]))
        # The recorder retains duplicate active nodes; report membership without assuming duplicate stacking.
        active = set(r["effects"])
        unknown_effects.update(active - effects.keys())
        watch = sorted(e for e in active if watched(e))
        key = (npc, phase_from_flags(context), tuple(watch), r["max_hp"],
               context.get("native_package"), context.get("params_changed"))
        if key not in groups:
            base_hp = npcs[npc].get("hp", 0)
            groups[key] = dict(npc=npc, phase_from_flags=key[1], native_package=key[4],
                params_changed=key[5],
                watched_active=watch, watched_declared=sorted(e for e in declared if watched(e)),
                watched_additional=sorted(e for e in active-declared if watched(e)),
                watched_declared_not_active=sorted(e for e in declared-active if watched(e)),
                active_stat_effects=[dict(id=e, declared=e in declared,
                    game_clear_bonus=bool(effects[e].get("bGameClearBonus", 0)),
                    rates={k: effects[e].get(k, 1) for k in RATES}) for e in sorted(active & effects.keys())
                    if any(effects[e].get(k, 1) != 1 for k in RATES)],
                base_hp=base_hp, observed_max_hp=r["max_hp"],
                observed_hp_ratio=r["max_hp"] / base_hp if base_hp else None,
                nominal_static_rates=rates(declared, effects),
                samples=0, labels=[], min_distance_m=None)
        g = groups[key]
        g["samples"] += 1
        label = sweep.get("label", sessions.get(session, {}).get("label", ""))
        if label and label not in g["labels"]:
            g["labels"].append(label)
        distance = r.get("distance_m")
        if distance is not None:
            g["min_distance_m"] = distance if g["min_distance_m"] is None else min(distance, g["min_distance_m"])
    return dict(schema=1, actor_records=actors, unreadable_effect_lists=failures,
        missing_npcs=dict(sorted(missing.items())), unknown_effect_ids=dict(sorted(unknown_effects.items())),
        vanilla_groups=sorted(groups.values(), key=lambda g: (g["phase_from_flags"], g["npc"], g["observed_max_hp"])),
        limits=["Flags do not prove a preloaded actor is active or nearby.",
                "PlayerIns object counts do not establish party size; party scaling remains unverified.",
                "Additional effects may come from AI/TAE/events, not necessarily progression.",
                "Nominal products ignore engine stacking/priority; observed HP is reported independently.",
                "An installed native package or changed live params is not an unmodified baseline."])


def load_records(path):
    # Ignore only a final partial write, never malformed data in the middle.
    with Path(path).open(encoding="utf-8") as stream:
        for line in stream:
            if not line.endswith("\n"):
                return
            if line.strip():
                yield json.loads(line)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("static", "report"))
    parser.add_argument("--input", type=Path, default=ROOT / "logs/scaling_survey.jsonl")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    param = ROOT / "extracted/nightreign/params"
    inputs = [param / "NpcParam.json", param / "SpEffectParam.json"]
    if args.mode == "static":
        report = static_audit()
        inputs += [p for p in (ROOT / "extracted/ds3/params").glob("*.json")
                   if p.name in ("NpcParam.json", "SpEffectParam.json", "AtkParam_Npc.json")]
        attacks = param / "AtkParam_Npc.json"
        if attacks.exists():
            inputs.append(attacks)
        installed = ROOT / "extracted/nightreign/installed_params/NpcParam.json"
        if installed.exists():
            inputs.append(installed)
    else:
        imported = set()
        for d in imported_definitions(ROOT):
            imported.add(d.get("spawn", {}).get("npc_param"))
        report = summarize(load_records(args.input), rows(inputs[0]), rows(inputs[1]), imported)
        inputs.append(args.input)
    catalog = ROOT / "data/enemies.json"
    if catalog.exists():
        inputs.append(catalog)
    inputs += sorted(ROOT.glob("bosses/*/*/boss.json"))
    report["input_sha256"] = provenance(inputs)
    output = args.output or ROOT / f"extracted/scaling/{'static' if args.mode == 'static' else 'runtime'}_report.json"
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(output)
    if args.mode == "static":
        print(f"{len(report['effects'])} watched effects; "
              f"{sum(e['npc_reference_count'] > 0 for e in report['effects'])} have static NPC references; "
              f"{len(report['ds3_crossovers'])} DS3 crossover pairs")
        for p in report["ds3_crossovers"]:
            print(f"{p['name']}: nominal source HP {p['source_nominal_hp']:.1f}, native {p['native_nominal_hp']:.1f}, "
                  f"ratio {p['native_per_source_effective_hp']:.3f}")
    else:
        print(f"{report['actor_records']} actor samples; {len(report['vanilla_groups'])} vanilla groups; "
              f"{report['unreadable_effect_lists']} unreadable effect lists")


if __name__ == "__main__":
    main()
