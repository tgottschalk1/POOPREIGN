"""Read-only installed-universal validation plus deterministic distribution/seed audits.

The optional seed audit compiles plans in memory against the journal's preserved
base index. It never replaces the installed package or runs a game.
"""
import argparse
from collections import Counter
import json
from pathlib import Path
import sys

from native_encounters import Compiler, ROOT, OWNED, read, write, digest
from validate_native_package import validate


def audit_roles(compiler, plan):
    """Reconcile every selected encounter against its source placement role."""
    from universal_pools import native_role
    roster = read(ROOT/"data/poopreign/native_roster.json")
    boss_models = set(roster.get("major_boss_models",[]))
    entries = {e["id"]:e for e in compiler.entries}
    for entry in compiler.entries:
        if "enemy" not in entry["pools"]:
            continue
        roots = {a["id"] for s in entry["spawn"]["stages"] for a in s["actors"]}
        dependencies, pending = set(), list(roots)
        while pending:
            d = compiler.defs[pending.pop()]
            for child in [d.get("successor",{}).get("id"), *[c["id"] for c in d.get("companions",[])]]:
                if child and child not in dependencies:
                    dependencies.add(child)
                    pending.append(child)
        for member in entry["members"]:
            d = compiler.defs[member]
            from difficulty import profile
            role = profile(d, compiler.spawn_policy.ratings)["role"] if compiler.spawn_policy else ("boss" if d.get("kind") in ("boss","miniboss") else "enemy")
            # Source enemy cohorts may own a boss-rated dependency (Angel's
            # Pilgrim), as may TUNG's reserved hit successor. Only declared,
            # reachable dependencies qualify; a boss root never becomes a mob.
            source_dependency = member not in roots and member in dependencies
            if role == "boss" and not source_dependency:
                raise RuntimeError("Boss member in normal-enemy pool: "+member)
            if d.get("native_assets") and not source_dependency:
                npc = d["spawn"]["npc_param"]
                if native_role(d["spawn"]["model"], {**compiler.npcs[npc],"id":npc}, compiler.boss_npcs,boss_models) != "enemy":
                    raise RuntimeError("Native boss/unknown tier in normal-enemy pool: "+member)
    # NPC -> model mapping comes from original source maps, independently of
    # generated replacement definitions or their claimed role.
    high_boss_npcs = set()
    for path in (ROOT/"extracted/nightreign/native_encounters/inventory").glob("*.msb.json"):
        high_boss_npcs.update(p["NpcParamId"] for p in read(path)["Enemies"]
                             if 7500 <= int(p["ModelName"][1:]) <= 7999)
    counts = Counter()
    for encounter in plan["encounters"]:
        # A Night's pre-boss wave is an ordinary-enemy contract even where the native
        # wave used boss-range models (Gladius's hounds); its boss arrives separately.
        boss = encounter["category"] == "night_boss" or (encounter["category"] != "night_wave" and (
            encounter.get("native_completion_flag",0) or any(
            int(npc) in compiler.boss_npcs | high_boss_npcs for npc in encounter["original_composition"])))
        role = "boss" if boss else "enemy"
        if role not in entries[encounter["encounter"]]["pools"]:
            raise RuntimeError("Selected encounter violates original slot role: "+encounter["slot"])
        counts[role] += 1
    return dict(counts)


def audit(seeds):
    errors = validate()
    if errors:
        raise RuntimeError("; ".join(errors))
    installed = read(ROOT/"data/poopreign/native_manifest.json")
    if installed.get("mode") != "universal":
        raise RuntimeError("Universal mode is not installed")
    journal = read(OWNED)
    index = next(r for r in journal["files"] if r["path"] == "data/poopreign/installed_rows.json")
    if digest(index["backup"]) != index["previous"]:
        raise RuntimeError("Preserved base availability index changed")
    availability = read(index["backup"])
    if installed.get("world_spawns"):
        # Daytime themes deliberately retain vanilla sites/deferred maps and
        # ignore guard ratings. The old all-slots/rating-distribution audit is
        # a different contract and must not report those choices as omissions.
        from build_world_spawns import audit as audit_world
        regulation = next(r for r in journal["files"] if r["path"] == "mod/regulation.bin")
        source = Path(regulation["backup"]).parents[2]
        previous = read(source/"plan.json")
        results = []
        for seed in seeds:
            compiler = Compiler(seed, mode="universal", availability=availability,
                                world_only=True, preserved_plan=previous)
            plan = compiler.plan()
            result = audit_world(compiler, plan, previous)
            if seed == installed["seed"]:
                actual = {e["slot"]: (e["encounter"], e.get("site_theme")) for e in plan["encounters"]}
                expected = {e["slot"]: (e["encounter"], e.get("site_theme")) for e in installed["encounters"]}
                if actual != expected:
                    raise RuntimeError("Regenerating the installed daytime seed changed its choices")
                result["installed_choices_reproduced"] = True
            result.update(maps=len(plan["maps"]), encounters=len(plan["encounters"]),
                          site_themes=dict(Counter(s["id"] for s in plan["world_spawns"]["sites"])))
            results.append(result)
            print(json.dumps(result), flush=True)
        write(ROOT/"extracted/poopreign/universal_seed_audit.json",
              dict(installed_seed=installed["seed"], selection_system="world_themes", seeds=results))
        return results
    results = []
    for seed in seeds:
        compiler = Compiler(seed, mode="universal", availability=availability)
        plan = compiler.plan()
        if plan["coverage"]["supported_retained"]:
            raise RuntimeError(f"Seed {seed} retains supported hostile placements")
        role_counts = audit_roles(compiler, plan)
        counts = Counter(e["encounter"] for e in plan["encounters"])
        if compiler.spawn_policy:
            for e in plan["encounters"]:
                band = compiler.spawn_policy.band(e["spawn_location"])
                source = next(x for x in compiler.entries if x["id"] == e["encounter"])
                owner_poi = source.get("authored_custom") and source.get("owner_any_poi") and source.get("placement") == "poi" and e["category"] == "poi_boss"
                if not band["min"] <= e["difficulty"] <= band["max"] and not owner_poi:
                    raise RuntimeError("Spawn rating violates destination band: " + e["slot"])
                expected = source["weight"]
                if e["selection_weight"] != expected:
                    raise RuntimeError("Spawn selection weight differs from pool: " + e["slot"])
        distribution = {}
        destinations = compiler.spawn_policy.data["locations"] if compiler.spawn_policy else ("enemy","boss","night1","night2")
        for pool in destinations:
            if compiler.spawn_policy:
                role = "boss" if "boss" in pool or pool in ("night1", "night2") else "enemy"
                band = compiler.spawn_policy.band(pool)
                # Authored POI groups have an explicit, separate bounded chance;
                # they are not ordinary exponential-weight distribution votes.
                eligible = [e for e in compiler.entries if not e.get("owner_any_poi") and role in e["pools"] and (not e.get("night_only") or pool in e["pools"]) and band["min"] <= e["difficulty"] <= band["max"]]
                if not eligible:
                    raise RuntimeError("No rated entries for " + pool)
                import math
                raw = {e["id"]: e["weight"] * math.exp(-abs(e["difficulty"]-band["target"])/compiler.spawn_policy.data["spread"]) for e in eligible}
            else:
                eligible = [e for e in compiler.entries if pool in e["pools"]]
                raw = {e["id"]: 1 for e in eligible}
            samples = max(10000, len(eligible)*50)
            draws = Counter(compiler.select(eligible, -999, f"distribution/{pool}/{n}", location=pool)[0]["id"] for n in range(samples))
            expected = {id_: samples*w/sum(raw.values()) for id_,w in raw.items()}
            chi2 = sum((draws[e["id"]]-expected[e["id"]])**2/expected[e["id"]] for e in eligible)
            if chi2 > len(eligible)*1.6 or len(draws) != len(eligible):
                raise RuntimeError(f"Unexpected distribution for seed {seed} {pool}: chi2={chi2}")
            distribution[pool] = dict(entries=len(eligible), draws=samples, min=min(draws.values()),
                                      max=max(draws.values()), chi2=chi2)
        result = dict(seed=seed, maps=len(plan["maps"]), encounters=len(plan["encounters"]),
                      coverage={k:v for k,v in plan["coverage"].items() if k!="maps"},
                      distinct_selected=len(counts), slot_roles=role_counts, distribution=distribution)
        results.append(result)
        print(json.dumps(result),flush=True)
    output = ROOT/"extracted/poopreign/universal_seed_audit.json"
    write(output,dict(installed_seed=installed["seed"],seeds=results))
    return results


if __name__ == "__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seeds",type=int,nargs="+",default=[201030])
    args=parser.parse_args()
    audit(args.seeds)
