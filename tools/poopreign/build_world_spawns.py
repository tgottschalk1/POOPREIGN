"""Stage/install daytime theme spawning while preserving installed Night fights.

Staging reads the journal's clean combined regulation without uninstalling the
working package. Installation is the final step after map/event/message and
regulation round trips. No game is launched. Shifting Earth overrides are removed
by the normal ownership journal, restoring their original native content.
"""
import argparse
from collections import Counter
from datetime import datetime
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

import native_encounters as native
from daytime_lots import DaytimeLots


def previous_package():
    if not native.OWNED.exists():
        raise RuntimeError("Daytime migration requires an installed package to preserve the owner's Night fights")
    journal = native.read(native.OWNED)
    if journal.get("state") != "installed":
        raise RuntimeError("Finish/recover the existing package transaction before migrating daytime spawns")
    for row in journal["files"]:
        target = native.owned_target(row["path"])
        actual = native.digest(target) if target.exists() else None
        if actual != row["installed"]:
            raise RuntimeError("Installed package was edited externally: " + row["path"])
        if row["previous"] and native.digest(row["backup"]) != row["previous"]:
            raise RuntimeError("Preserved package backup changed: " + row["path"])
    regulation = next(r for r in journal["files"] if r["path"] == "mod/regulation.bin")
    source = Path(regulation["backup"]).parents[2]
    plan = native.read(source / "plan.json")
    manifest = native.read(native.MANIFEST)
    if any(plan[k] != manifest[k] for k in ("seed", "night", "encounters", "custom_nightlord")):
        raise RuntimeError("Installed package and its staged plan disagree; cannot preserve deferred fights")
    index = next(r for r in journal["files"] if r["path"] == "data/poopreign/installed_rows.json")
    return journal, source, plan, native.read(index["backup"]), Path(regulation["backup"])


def audit(compiler, plan, previous):
    if plan["coverage"]["unexpected_retained"]:
        raise ValueError("Unexpected supported native placements remain; inspect the coverage report")
    old = {e["slot"]: e for e in previous["encounters"] if e["map"] in compiler.preserved_maps}
    current = {e["slot"]: e for e in plan["encounters"] if e["map"] in compiler.preserved_maps}
    if current != old or plan["night"] != previous["night"] or plan["custom_nightlord"] != previous["custom_nightlord"]:
        raise ValueError("A deferred Night/Nightlord encounter changed")
    changed_maps = [m for m in plan["maps"] if m["map"] not in compiler.preserved_maps]
    if any(int(m["map"].split("_")[-1]) // 10 for m in changed_maps if m["map"].startswith("m60_")):
        raise ValueError("A changed-world/Shifting Earth map was modified")
    import placement_rules
    if any(placement_rules.site_type(m["map"]) == "Flask church" for m in changed_maps):
        raise ValueError("A Flask church grace or altar map was modified")
    for m in changed_maps:
        source = native.INVENTORY / (m["map"] + ".emevd.json")
        if not source.exists():
            continue
        calls = {i: fn for i, fn, _ in native.calls(native.read(source))}
        if any(calls.get(i) not in {90015002, *native.DAY_BOSS_COMBAT_TARGETS} for i in m["suppress_calls"]):
            raise ValueError("A native call outside the replaced boss contract was suppressed: " + m["map"])
    if any(member["registry"].startswith("hd2.") for e in plan["encounters"] for member in e["members"]):
        raise ValueError("An Automaton escaped the future invasion-only roster")
    if compiler.world_spawns.policy.get("unique_imported_themes"):
        imported = [s["id"] for s in plan["world_spawns"]["sites"] if not s["vanilla"]]
        if len(imported) != len(set(imported)):
            raise ValueError("An imported theme was selected at two distinct sites")
        bosses = {}
        for e in plan["encounters"]:
            site = e.get("site_key")
            if site and e["health_bar_mode"] != "native_enemy":
                if bosses.setdefault(e["encounter"], site) != site:
                    raise ValueError("A daytime boss recipe was selected at two distinct sites: " + e["encounter"])
    rows = {(r["param"], r["id"]): r for r in plan["rows"]}
    old_rows = {(r["param"], r["id"]): r for r in previous["rows"]}
    deferred_npcs = {a["npc"] for m in compiler.preserved_maps.values() for a in m["actors"]}
    if any(rows["NpcParam", npc] != old_rows["NpcParam", npc] for npc in deferred_npcs):
        raise ValueError("A deferred Night/Nightlord actor stat row changed")
    if any(plan["names"].get(k) != v for k, v in previous["names"].items()):
        raise ValueError("A deferred HUD name changed")
    dependencies = {a["registry"] for m in compiler.preserved_maps.values() for a in m["actors"]}
    checked = set()
    while dependencies:
        id_ = dependencies.pop()
        if id_ in checked:
            continue
        checked.add(id_)
        old_controller = previous["controller_eligibility"].get(id_)
        if compiler.controllers.get(id_) != old_controller:
            raise ValueError("Deferred combat controller changed: " + id_)
        dependencies.update((old_controller or {}).get("dependencies", []))
        for mapping in [previous.get("helper_npcs", {}), *previous.get("helper_npcs_by_team", {}).values()]:
            if id_ in mapping and rows["NpcParam", mapping[id_]] != old_rows["NpcParam", mapping[id_]]:
                raise ValueError("Deferred controller helper stat row changed: " + id_)
    entries = {e["id"]: e for e in compiler.actor_entries}
    castle_types = {x for t in compiler.world_spawns.policy["castle_themes"] for x in t["enemy_ids"]}
    site_choices = {s["site"]: s for s in plan["world_spawns"]["sites"]}
    guards, fields = Counter(), Counter()
    for record in plan["encounters"]:
        if record.get("selection_system") != "world_themes":
            continue
        entry = entries[record["encounter"]]
        site = site_choices[record["site_key"]]
        if site["id"]!="vanilla" and not placement_rules.allowed(compiler.world_spawns.placement_rules,site["id"],record["map"],site["castle"]):
            raise ValueError("Theme escaped the owner's approved POI types: "+record["slot"])
        roots = {a["id"] for s in entry["spawn"]["stages"] for a in s["actors"]}
        if "enemy" in entry["pools"]:
            if "central_castle" == record["site_key"] and not record.get("rare_enemy"):
                if not roots <= castle_types:
                    raise ValueError("Unapproved castle guard: " + record["slot"])
            if not record.get("rare_enemy") and not roots <= {e["canonical_registry"] for e in compiler.world_spawns.sites[record["site_key"]]["enemy_entries"]}:
                raise ValueError("Guard outside its site's selected theme: " + record["slot"])
            guards[site["id"]] += 1
            if site["castle"] and not record.get("rare_enemy"):
                theme=compiler.world_spawns.castle_theme(site)
                if theme and theme.get("slot_rosters"):
                    allowed=set(theme["slot_rosters"][record["castle_slot_role"]])
                    if not roots<=allowed:raise ValueError("Castle heavy/specialist in a weaker native slot")
                    if "minecraft.evoker" in roots and record.get("source_model") not in ("c4600","c2500"):
                        raise ValueError("Evoker outside Troll/Crucible replacement slot")
        elif entry.get("poi_leader_recipe"):
            all_recipes={**compiler.world_spawns.leader_policy["groups"],**compiler.world_spawns.leader_policy.get("castle_leaders",{})}
            recipe = all_recipes[entry["owner_theme_group"]]
            if recipe.get("scope") == "castle_only":
                if not site["castle"] or record["spawn_location"] != "elite_field_boss":
                    raise ValueError("Pontiff castle-only leader escaped its scope")
                if recipe.get("castle_theme") and site["id"]!=recipe["castle_theme"]:
                    raise ValueError("Named castle leader escaped its owner-assigned castle theme")
            elif site["id"] != entry["owner_theme_group"]:
                raise ValueError("Owner POI leader escaped its matching guard theme")
            expected = Counter({a["id"]: a["count"] for a in recipe["actors"]})
            actual = Counter(m["registry"] for m in record["members"] if m.get("after") is None and m["required"])
            if actual != expected:
                raise ValueError("Owner POI leader composition changed: " + record["slot"])
            for member in record["members"]:
                if member.get("hp_multiplier", 1) != 1:
                    hp = rows["NpcParam", member["npc"]]["set"].get("hp")
                    if hp != member["authored_base_hp"] or hp != int(member["source_base_hp"]*member["hp_multiplier"]+.5):
                        raise ValueError("Enderman leader HP override missing or stacked")
        elif not entry.get("authored_custom"):
            if site["castle"] or site["field"]:
                if "field_boss" not in entry.get("reviewed_roles", []):
                    raise ValueError("Unreviewed daytime field boss: " + record["slot"])
                lower = compiler.world_spawns.policy["elite_field_min_rating"]
                if (record["difficulty"] >= lower) != (record["spawn_location"] == "elite_field_boss"):
                    raise ValueError("Field-boss tier does not match its rating")
                fields[record["spawn_location"]] += 1
            elif "poi_boss" not in entry.get("reviewed_roles", []):
                raise ValueError("Unreviewed POI leader: " + record["slot"])
    castle_counts=Counter()
    for record in plan["encounters"]:
        if record.get("castle_slot_role") and not record.get("rare_enemy"):
            site=site_choices[record["site_key"]];theme=compiler.world_spawns.castle_theme(site)
            for member in record["members"]:
                key=(record["map"],member["variation"],site["id"],member["registry"])
                castle_counts[key]+=1
                if castle_counts[key]>theme.get("max_per_layout",{}).get(member["registry"],float("inf")):
                    raise ValueError("Castle specialist cap exceeded")
    testing = plan["world_spawns"].get("spawn_testing", {})
    if testing:
        actual = Counter(e["members"][0]["registry"] for e in plan["encounters"]
                         if e.get("selection_system") == "spawn_test")
        if actual != Counter(testing["placements"].keys()):
            raise ValueError("Expedition test placement receipt does not match the emitted encounters")
    return dict(deferred_encounters_preserved=len(old), deferred_maps_preserved=len(compiler.preserved_maps),
                deferred_actor_rows_preserved=len(deferred_npcs), guards_by_theme=dict(guards),
                field_bosses_by_tier=dict(fields), coverage={k: v for k, v in plan["coverage"].items() if k != "maps"},
                spawn_testing=testing, seed=plan["seed"], gameplay_tested=False)


def scaling_inputs(build, staging):
    base = build / "regulation.bin"
    runtime_path = build / "scaling_runtime.json"
    runtime = native.read(runtime_path)
    policy = native.read(native.ROOT / "data/scaling.json")
    if runtime["policy_sha256"] != hashlib.sha256(json.dumps(policy, sort_keys=True).encode()).hexdigest():
        raise ValueError("Staged regulation uses a different scaling policy")
    for relative, expected in runtime["matchup_inputs"].items():
        if native.digest(native.ROOT / relative) != expected:
            raise ValueError("Staged regulation uses a different matchup file: " + relative)
    availability = {"regulation_sha256": native.digest(base),
                    "comment": "Installed row availability, generated by index_installed_content.py"}
    source_hp = {}
    for table, key in (("NpcParam", "npc"), ("NpcThinkParam", "think")):
        path = staging / f"combined_{table}.json"
        subprocess.run([str(native.TOOL), "param-json", table, str(path)],
                       cwd=native.ROOT / "tools/smithbox", env={**os.environ, "NR_REGULATION": str(base)},
                       check=True)
        rows = native.read(path)["rows"]
        availability[key] = [r["id"] for r in rows]
        if key == "npc":
            source_hp = {r["id"]: r["fields"]["hp"] for r in rows}
    return base, runtime_path, availability, source_hp


def build(seed=None, install=False, scaling_build=None):
    journal, source, previous, availability, old_base = previous_package()
    base = old_base
    seed = previous["seed"] if seed is None else seed
    staging = native.ROOT / "extracted/poopreign/native_package" / f"daytime-{seed}-{datetime.now():%Y%m%d-%H%M%S}"
    staging.mkdir(parents=True)
    native.write(staging / "before_owned.json", journal)
    native.write(staging / "before_manifest.json", native.read(native.MANIFEST))
    runtime_relative = "data/scaling_runtime.json"
    installed_runtime = native.ROOT / runtime_relative
    staged_runtime, source_hp = None, None
    if scaling_build:
        base, staged_runtime, availability, source_hp = scaling_inputs(scaling_build.resolve(), staging)
    lots_path = staging / "native_lots.json"
    subprocess.run([str(native.TOOL), "param-json", "LotResultSmallBaseAndSpot", str(lots_path)],
                   cwd=native.ROOT / "tools/smithbox", env={**os.environ, "NR_REGULATION": str(base)}, check=True)
    daytime_lots = DaytimeLots(native.read(lots_path)["rows"])
    compiler = native.Compiler(seed, mode="universal", availability=availability, world_only=True,
                               preserved_plan=previous, daytime_lots=daytime_lots)
    if source_hp is not None:
        compiler._poi_source_hp = source_hp
    plan = compiler.plan()
    lot_rows = daytime_lots.amendments()
    daytime_lots.audit(lot_rows)
    plan["daytime_lot_rows"] = lot_rows
    plan["world_spawns"]["single_copy_variations"] = daytime_lots.imported
    plan["regulation_sha256"] = native.digest(base)
    if staged_runtime:
        plan["registry_files"][runtime_relative] = native.digest(staged_runtime)
    receipt = audit(compiler, plan, previous)
    receipt["lot_variation_amendments"] = len(lot_rows)
    native.write(staging / "plan.json", plan)
    native.write(staging / "audit.json", receipt)
    native.write(staging / "rows.json", dict(rows=[*plan["rows"], *lot_rows]))
    subprocess.run([str(native.TOOL), "poop-native-package", str(staging/"plan.json"), str(native.SOURCE), str(staging/"mod")], check=True)
    import extra_msg
    extra_msg.apply(staging / "mod")
    # Preserve the deferred binaries too, not merely their equivalent source
    # plans. This avoids changing their compression/layout on a tool update.
    for map_name in compiler.preserved_maps:
        for relative in (f"mod/map/mapstudio/{map_name}.msb.dcx", f"mod/event/{map_name}.emevd.dcx"):
            target = staging / relative
            shutil.copy2(native.ROOT / relative, target)
            if native.digest(target) != native.digest(native.ROOT / relative):
                raise ValueError("Deferred map/event binary changed during staging")
    sys.path.insert(0, str(native.ROOT / "tools/convert"))
    import build_sekiro_regulation
    work = build_sekiro_regulation.main(False, False, append_only=staging/"rows.json", base_regulation=base,
                                        append_lot_variations=bool(lot_rows))
    shutil.copy2(work/"regulation.bin", staging/"mod/regulation.bin")
    shutil.copy2(work/"preservation.json", staging/"preservation.json")
    # Verify that all compile-time inputs stayed still before removing the old
    # package. Refuse active importer edits rather than refreshing their hashes.
    for relative, expected in plan["registry_files"].items():
        path = staged_runtime if relative == runtime_relative and staged_runtime else native.ROOT / relative
        if native.digest(path) != expected:
            raise RuntimeError("Input changed while staging; installation deferred: " + relative)
    native.write(staging/"audit.json", dict(receipt, staged=True, installed=False))
    if install:
        native.closed()
        current_journal, _, current_plan, _, _ = previous_package()
        if current_journal != journal or current_plan != previous:
            raise RuntimeError("Installed package changed while staging; no installation performed")
        if staged_runtime:
            shutil.copy2(installed_runtime, staging / "before_scaling_runtime.json")
        native.uninstall()
        try:
            if staged_runtime:
                native.closed()
                shutil.copy2(base, native.ROOT / "mod/regulation.bin")
                shutil.copy2(staged_runtime, installed_runtime)
                native.write(native.ROOT / "data/poopreign/installed_rows.json", availability)
            native.install(staging, plan)
            from validate_native_package import validate
            errors = validate()
            if errors:
                raise RuntimeError("; ".join(errors))
        except Exception:
            if native.OWNED.exists():
                native.uninstall()
            if staged_runtime:
                shutil.copy2(old_base, native.ROOT / "mod/regulation.bin")
                shutil.copy2(staging / "before_scaling_runtime.json", installed_runtime)
                index = next(r for r in journal["files"] if r["path"] == "data/poopreign/installed_rows.json")
                shutil.copy2(index["backup"], native.ROOT / index["path"])
            # Restore the exact known previous package, not a freshly generated
            # plan. Its pre-existing stale planning receipt is preserved too.
            native.install(source, previous)
            raise
        native.write(staging/"audit.json", dict(receipt, staged=True, installed=True, launch_preflight_passed=True))
    print(f"Daytime themes {'installed' if install else 'staged'}: seed {seed}, {len(plan['maps'])} maps, {len(plan['encounters'])} encounters.")
    print(f"Deferred fights unchanged; {receipt['coverage']['intentional_retained']} intentional vanilla placements; zero unexplained supported gaps.")
    print(staging)
    return staging


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int)
    parser.add_argument("--install", action="store_true")
    parser.add_argument("--scaling-build", type=Path, help="Stage against a validated combined regulation build")
    args = parser.parse_args()
    build(args.seed, args.install, args.scaling_build)
