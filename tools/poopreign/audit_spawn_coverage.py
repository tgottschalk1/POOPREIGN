"""Audit roster assignments against installed encounters and compiled spawn choices.

Writes a separate review workbook; never edits owner authoring sheets or enables
content. A reserved role, Lab button, or disabled invasion is not an automatic
expedition spawn route. Re-run after installing a native package.
"""
import argparse
from collections import Counter, defaultdict
from datetime import datetime, timezone
import json
from pathlib import Path

import poi_group_workbook
import universal_pools

ROOT = universal_pools.ROOT
OUTPUT = ROOT / "docs/Nightreign_Spawn_Coverage.xlsx"
REPORT = ROOT / "extracted/poopreign/spawn_coverage_audit.json"
AVAILABLE = {"PLAYABLE", "EXISTING", "IMPLEMENTED_PENDING_USER_TEST", "COMPLETE"}


def read(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def installed_plan():
    journal = read(ROOT / "extracted/poopreign/native_owned.json")
    if journal.get("state") != "installed":
        raise ValueError("A fully installed native package is required for this audit")
    regulation = next(r for r in journal["files"] if r["path"] == "mod/regulation.bin")
    path = Path(regulation["backup"]).parents[2] / "plan.json"
    return path, read(path)


def stage_actor_ids(stages):
    for stage in stages:
        for actor in stage.get("actors", []):
            if actor.get("id"):
                yield actor["id"]
        for branch in stage.get("branches", []):
            for actor in branch.get("spawn", []):
                if actor.get("id"):
                    yield actor["id"]


def audit(plan_path=None):
    current_path, current = installed_plan()
    plan = read(plan_path) if plan_path else current
    definitions = universal_pools.definitions()
    groups = poi_group_workbook.build(poi_group_workbook.load_workbook_choices(poi_group_workbook.WORKBOOK))
    review = read(ROOT / "data/poopreign/encounter_rework.json")["review"]["resolved_choices"]
    leaders = read(ROOT / "data/poopreign/poi_leaders.json")
    policy = read(ROOT / "data/poopreign/world_spawns.json")
    exceptions = read(ROOT / "data/poopreign/enemy_placement_exceptions.json")
    controllers = plan["controller_eligibility"]
    assignments, roles, parents, planned, selected, routes = [defaultdict(set) for _ in range(6)]
    exclusions = defaultdict(set)
    roots = defaultdict(list)
    for entry in plan["actor_pool"]:
        if entry.get("canonical_registry"):
            roots[entry["canonical_registry"]].append(entry)
    for entry in plan.get("actor_exclusions", []):
        id_ = entry.get("registry") or entry.get("encounter", "").removeprefix("universal.")
        exclusions[id_].add(entry["reason"])
    for id_, rule in exceptions["pre_night_reserves"].items():
        assignments[id_].add("Pre-boss reserve: " + rule.get("wave_themes", "authored night approaches"))
    for row in review.values():
        for id_ in row["source_registry_ids"]:
            roles[id_].update(row["roles"])
    for id_, accepted in list(roles.items()):
        target, seen = id_, set()
        while target not in seen and definitions.get(target, {}).get("equivalent_to"):
            seen.add(target)
            target = definitions[target]["equivalent_to"]
        if target not in seen:
            roles[target].update(accepted)
    for id_, definition in definitions.items():
        children = {definition.get("successor", {}).get("id"),
                    *[a["id"] for a in definition.get("companions", [])],
                    *controllers.get(id_, {}).get("dependencies", []),
                    *controllers.get(id_, {}).get("reinforcements", [])}
        for child in children - {None, id_}:
            parents[child].add(id_)
    for id_, rule in exceptions.get("encounter_only", {}).items():
        parents[id_].add(rule["parent"])
    for entry in current["encounters"]:
        for member in entry["members"]:
            selected[member["registry"]].add(entry["map"])
    for entry in plan["encounters"]:
        for member in entry["members"]:
            label = "Expedition test placement: " if entry.get("selection_system") == "spawn_test" else "Compiled encounter: "
            routes[member["registry"]].add(label + entry["map"])
    # Original native placements that the installed package actually retains.
    removed = {m["map"]: set(m["remove"]) for m in plan["maps"]}
    for id_, definition in definitions.items():
        if not definition.get("native_assets"):
            continue
        for evidence in definition.get("evidence", []):
            map_name, separator, part = evidence.partition("/")
            if separator and map_name.startswith("m") and part not in removed.get(map_name, set()):
                routes[id_].add("Retained native placement: " + evidence)
    options = defaultdict(list)
    for site in plan["world_spawns"]["sites"]:
        for group in site["options"]:
            options[group].append(site["site"])
    group_rows = []
    for group in groups["groups"]:
        gid = group["id"]
        members = set(group["enemy_ids"])
        for boss in group["boss_options"]:
            members.update(review.get(boss["id"], {}).get("source_registry_ids", []))
        recipe = leaders["groups"].get(gid, {})
        eligible_key = recipe.get("castle_theme", gid)
        members.update(a["id"] for a in recipe.get("actors", []))
        for id_ in members:
            assignments[id_].add(gid)
            # A theme option admits some guard types, not necessarily every
            # member: single-actor script/arena constraints still apply.
            for entry in roots[id_]:
                is_guard = id_ in group["enemy_ids"] and "enemy" in entry["pools"]
                is_boss = id_ not in group["enemy_ids"] and "poi_boss" in entry["pools"]
                if options[gid] and (is_guard or is_boss):
                    d = definitions[id_]
                    if is_guard and (d.get("successor") or d.get("companions")):
                        continue
                    routes[id_].add("Eligible POI theme: " + gid)
            if options[eligible_key] and any(a["id"] == id_ for a in recipe.get("actors", [])):
                if any(e["id"] == recipe["id"] for e in plan["actor_pool"]):
                    routes[id_].add("Eligible leader recipe: " + recipe["id"])
        reason = ""
        if not options[eligible_key]:
            if group.get("leader_scope") == "castle_only":
                reason = "Castle-only; evaluated through castle themes, not ordinary POIs."
            elif gid == "poi_group.petrichor_elders":
                reason = "Grandparent requires an open arena, but owner permits Major ruins only; all supported ruins fail clearance rules."
            else:
                holds = {h["reason"] for h in plan["world_spawns"].get("held", []) if h["theme"] == gid}
                reason = "; ".join(sorted(holds)) or "No compatible compiled site; investigate placement/controller constraints."
        group_rows.append(dict(id=gid, name=group["area"], eligible_sites=len(options[eligible_key]),
                               selected_sites=sum(s["id"] == eligible_key for s in plan["world_spawns"]["sites"]),
                               members=sorted(members), reason=reason))
    for theme in policy["castle_themes"]:
        for id_ in theme["enemy_ids"]:
            assignments[id_].add("Castle: " + theme["id"])
            if options[theme["id"]] and roots[id_]:
                routes[id_].add("Eligible castle theme: " + theme["id"])
    for gid, recipe in leaders.get("castle_leaders", {}).items():
        for actor in recipe["actors"]:
            assignments[actor["id"]].add("Castle leader: " + gid)
            if any(e["id"] == recipe["id"] for e in plan["actor_pool"]) and options[gid]:
                routes[actor["id"]].add("Eligible castle leader: " + recipe["id"])
    for id_, entries in roots.items():
        if any("field_boss" in e["pools"] for e in entries):
            routes[id_].add("Eligible reviewed field boss")
    rare = read(ROOT / "data/poopreign/rare_enemies.json")
    if rare.get("enabled"):
        for entry in rare["entries"]:
            id_ = entry.get("registry", entry.get("id"))
            if id_ in roots:
                assignments[id_].add("Global rare enemy")
                routes[id_].add("Independent rare-slot roll")
    for design in read(ROOT / "data/poopreign/night_encounters.json")["encounters"]:
        for id_ in stage_actor_ids(design["stages"]):
            planned[id_].add("Deferred night: " + design["name"])
    for design in read(ROOT / "data/poopreign/custom_nightlords.json")["entries"]:
        for id_ in stage_actor_ids(design.get("stages", [])):
            planned[id_].add("Authored design: " + design["name"])
    invasions = read(ROOT / "data/poopreign/invasions_runtime.json")
    for entry in invasions["entries"]:
        if invasions["enabled"] and entry["enabled"] and entry["status"] == "READY":
            for segment in entry["graph"]["segments"]:
                for actor in segment["actors"]:
                    routes[actor["id"]].add("Enabled invasion: " + entry["name"])
    # Phases, companions and runtime summons inherit the parent's real routes.
    # A seen-set/fixed point handles recursive summon definitions safely.
    inherited = set()
    for _ in range(len(definitions)):
        added = False
        for child, owners in parents.items():
            if child not in routes or not routes[child]:
                owner = next((p for p in sorted(owners) if routes[p]), None)
                if owner:
                    routes[child].add("Encounter-owned dependency of " + owner)
                    inherited.add(child)
                    added = True
        if not added:
            break
    rows = []
    for id_, d in sorted(definitions.items()):
        usable = d.get("spawnable") and str(d.get("status", "")).upper() in AVAILABLE
        state, issue = "Covered", ""
        if not routes[id_]:
            if id_ in groups["unassigned_review_bosses"]:
                state, issue = "Placement decision", groups["unassigned_review_bosses"][id_]
            elif not usable:
                state = "Source held / support"
                issue = "; ".join(sorted(exclusions[id_])) or str(d.get("status", "UNKNOWN"))
            elif id_.startswith("hd2."):
                state, issue = "Invasion reserved", "Invasion-only roster; no enabled authored invasion uses this unit."
            elif id_ in exceptions["pre_night_reserves"]:
                state, issue = "Pre-night reserved", exceptions["pre_night_reserves"][id_]["reason"]
            elif id_ in parents:
                state, issue = "Encounter owned / held", "Only through listed parent encounters; none has a compiled route in this package."
            elif d.get("equivalent_to"):
                state, issue = "Alias", "Use " + d["equivalent_to"]
            elif assignments[id_]:
                state, issue = "Assigned but blocked", "Assigned theme/role has no usable automatic spawn route in this package."
            elif planned[id_]:
                state, issue = "Design only", "Appears in an authored/deferred encounter, but no compiled automatic route."
            elif d.get("origin") == "existing":
                state, issue = "Native adapter held", "; ".join(sorted(exclusions[id_])) or "No retained representative placement or compiled adapter."
            else:
                state, issue = "Needs placement review", "No grouping or live automatic route found."
        if id_ == "ror2.voidjailer" and not routes[id_] and id_ not in exceptions["pre_night_reserves"]:
            state, issue = "Placement decision", "Owner removed Void Incursion daytime theme; other references are deferred designs only. Choose invasion/other placement if desired."
        if id_ in ("ds1.capra_demon", "granny.granny"):
            issue = "POI route held: " + ("requires two correct source dogs." if id_.startswith("ds1.") else "requires separately authored weaker HP variant.")
        if id_ == "ror2.grandparent":
            issue = "POI theme cannot be selected: Major ruins only conflicts with the open-arena requirement."
        if id_ in groups["unassigned_review_bosses"]:
            issue = groups["unassigned_review_bosses"][id_] + " Any listed test placement is separate from a normal group assignment."
        if id_ == "ds3.sulyvahns_beast" and not any(id_ in t["enemy_ids"] for t in policy["castle_themes"]):
            issue = "Frozen Court is castle-only, but its approved castle guard list explicitly excludes this beast; choose another route."
        if id_ == "ds1.sif" and "field_boss" in roles[id_] and not usable:
            issue = "Field-boss role approved. Source is still PARTIAL; keep normal selection held until the source import is ready."
        if id_ == "ror2.parent" and not routes[id_]:
            issue = "Only assigned to Petrichor elders; that theme is blocked by Grandparent's ruins/open-arena conflict."
        if routes[id_] and id_ in inherited:
            state = "Encounter owned"
        if routes[id_] and all(route.startswith("Expedition test placement:") for route in routes[id_]) and not usable:
            state = "Test placement only"
            issue = (issue + " " if issue else "") + "Experimental test placement exists; source readiness still excludes normal random selection."
        rows.append(dict(id=id_, name=d.get("display_name", id_), game=d.get("source_game", "Unknown"),
                         origin=d.get("origin", "unknown"), status=d.get("status", "UNKNOWN"),
                         usable=bool(usable), kind=d.get("kind", ""), coverage=state,
                         assignments=sorted(assignments[id_]), roles=sorted(roles[id_]),
                         routes=sorted(routes[id_]), installed_maps=sorted(selected[id_]),
                         parents=sorted(parents[id_]), planned=sorted(planned[id_]),
                         exclusions=sorted(exclusions[id_]), issue=issue))
    return dict(schema=1, generated_utc=datetime.now(timezone.utc).isoformat(),
                installed_plan=str(current_path.relative_to(ROOT)), candidate_plan=str(Path(plan_path).resolve().relative_to(ROOT)) if plan_path else "",
                seed=plan["seed"], registry_count=len(definitions), excluded_scope=["Hollow Knight and Silksong 2D fights"],
                counts=dict(Counter(r["coverage"] for r in rows)),
                imported_counts=dict(Counter(r["coverage"] for r in rows if r["origin"] == "import")),
                gameplay_tested=False, rows=rows, groups=group_rows)


def export(report, path=OUTPUT):
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.worksheet.table import Table, TableStyleInfo
    wb = Workbook()
    wb.remove(wb.active)
    headers = ["Name", "Game", "Registry ID", "Readiness", "Coverage", "Groupings", "Reviewed roles", "Spawn routes",
               "Installed encounter maps", "Parent encounters", "Planning references", "Exclusions", "Issue / next step"]

    def sheet(name, labels, values):
        ws = wb.create_sheet(name)
        ws.append(labels)
        for row in values:
            ws.append(["; ".join(v) if isinstance(v, list) else v for v in row])
        ws.freeze_panes = "C2"
        for cell in ws[1]:
            cell.font = Font(color="FFFFFF", bold=True)
            cell.fill = PatternFill("solid", fgColor="243B53")
        for column in ws.columns:
            ws.column_dimensions[column[0].column_letter].width = 48 if column[0].value in (
                "Issue / next step", "Spawn routes", "Planning references", "Reason") else 30
        for row in ws.iter_rows(min_row=2):
            for cell in row:
                cell.alignment = Alignment(wrap_text=True, vertical="top")
        if ws.max_row > 1:
            table = Table(displayName="Coverage" + str(len(wb.worksheets)), ref=ws.dimensions)
            table.tableStyleInfo = TableStyleInfo(name="TableStyleMedium2", showRowStripes=True)
            ws.add_table(table)
        return ws

    sheet("Read me", ["Field", "Value"], [
        ["Generated UTC", report["generated_utc"]], ["Seed", report["seed"]],
        ["Installed plan", report["installed_plan"]], ["Candidate plan", report["candidate_plan"]],
        ["Scope", f"{report['registry_count']} registry entries; 2D fights excluded at owner's request"],
        ["Covered", "Installed encounter, retained native placement, or eligible compiled spawn choice; not guaranteed every run."],
        ["Planning references", "Authored designs are not automatic routes unless present in the installed package. Archives are not counted."],
        ["Source held / support", "Unbuilt/partial imports and technical helpers; not missing normal-enemy votes."],
        ["Test placement only", "Experimental source imports retained at dedicated test locations; their normal lottery holds still apply."],
        ["Verification", "Structural audit only; no game launched. Existing authoring workbooks remain unchanged."],
        ["Refresh", "tools/.venv/Scripts/python.exe tools/poopreign/audit_spawn_coverage.py"],
    ])
    keys = ["name", "game", "id", "status", "coverage", "assignments", "roles", "routes", "installed_maps", "parents", "planned", "exclusions", "issue"]
    flagged = [r for r in report["rows"] if r["origin"] == "import" and
               (r["coverage"] not in ("Covered", "Encounter owned", "Source held / support", "Alias") or
                r["coverage"] in ("Covered", "Encounter owned") and r["issue"])]
    sheet("Flagged imports", headers, [[r[k] for k in keys] for r in flagged])
    decisions = [r for r in report["rows"] if r["coverage"] == "Placement decision" or
                 r["id"] in ("ror2.grandparent", "ror2.parent") and r["issue"]]
    sheet("Placement decisions", headers, [[r[k] for k in keys] for r in decisions])
    sheet("All imports", headers, [[r[k] for k in keys] for r in report["rows"] if r["origin"] == "import"])
    sheet("Native roster", headers, [[r[k] for k in keys] for r in report["rows"] if r["origin"] == "existing"])
    sheet("Group viability", ["Group", "Name", "Eligible sites", "Selected sites", "Members", "Reason"],
          [[g[k] for k in ("id", "name", "eligible_sites", "selected_sites", "members", "reason")] for g in report["groups"]])
    sheet("Counts", ["Coverage", "All registry", "Imported registry"],
          [[key, value, report["imported_counts"].get(key, 0)] for key, value in report["counts"].items()])
    path.parent.mkdir(parents=True, exist_ok=True)
    wb.save(path)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plan", type=Path, help="Optionally compare a staged candidate with the installed package")
    args = parser.parse_args()
    report = audit(args.plan)
    REPORT.parent.mkdir(parents=True, exist_ok=True)
    REPORT.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    export(report)
    print(json.dumps({k: report[k] for k in ("registry_count", "excluded_scope", "counts", "imported_counts")}, indent=2))
    print(OUTPUT)


if __name__ == "__main__":
    main()
