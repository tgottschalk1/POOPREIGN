"""Edit/export shared spawn ratings without compiling, testing or installing.

  python tools/poopreign/difficulty_workbook.py export
  python tools/poopreign/difficulty_workbook.py import --workbook <edited.xlsx>
  python tools/poopreign/difficulty_workbook.py sync

The existing v8 encounter-composition workbook remains separate and untouched.
"""
import argparse
import json
import math
from pathlib import Path

import difficulty
import universal_pools

ROOT = difficulty.ROOT
WORKBOOK = ROOT / "docs/Nightreign_Spawn_Difficulty.xlsx"
FIELDS = ["id", "name", "source_game", "role", "rating", "weight", "source_progression", "basis", "confidence", "special", "status", "spawnable", "definition", "source_first_stage", "source_min_stage_clears", "source_route", "progression_rating", "challenge_adjustment", "community_notes", "source_urls", "evidence_scope", "research_date", "research_note", "source_director_cost", "source_typical_stage", "source_stage_scope", "rating_before_research", "registry_kind", "integration_hold", "integration_note", "intended_pools"]
EDITABLE = ("role", "rating", "weight", "source_progression", "basis", "confidence", "special", "source_first_stage", "source_min_stage_clears", "source_route")


def write(path, value):
    Path(path).write_text(json.dumps(value, indent=2, ensure_ascii=False) + "\n", encoding="utf8")


def roster():
    # All discovered identities are visible, but reference/provisional scores
    # cannot make an unknown actor or incomplete import eligible for combat.
    result = universal_pools.definitions()
    extra = ROOT / "data/poopreign/vanilla_nightlord_bosses.json"
    if extra.exists():
        for d in difficulty.read(extra)["entries"]:
            if d["id"] in result:
                raise ValueError("Nightlord planning identity collides with registry: " + d["id"])
            result[d["id"]] = d
    return result


def sync(seed_existing=False):
    data = difficulty.read(difficulty.RATINGS) if difficulty.RATINGS.exists() else dict(schema=1, entries={})
    if seed_existing:
        from initial_difficulty_ratings import seed
    added = 0
    aliases_path = ROOT / "tools/smithbox/Assets/Aliases/ER/Characters.json"
    aliases = {r["ID"]: r["Name"] for r in difficulty.read(aliases_path)} if aliases_path.exists() else {}
    for id_, definition in sorted(roster().items()):
        if id_ in data["entries"] or definition.get("spawn_difficulty"):
            continue
        if seed_existing and (id_.startswith(("native.", "nr."))):
            # Resolve unnamed NR rows from the local ER alias metadata without
            # changing the registry, models or any importer's files.
            import re
            definition = {**definition, "display_name": re.sub(r"\bc\d{4}\b", lambda m: aliases.get(m[0], m[0]), definition.get("display_name", ""))}
        data["entries"][id_] = seed(definition) if seed_existing else dict(
            rating=6 if definition.get("kind") in ("boss", "miniboss") else 5,
            role="boss" if definition.get("kind") in ("boss", "miniboss") else "enemy", weight=1,
            confidence="provisional", integration_hold=True, rating_usage="pending_review",
            source_progression="Not reviewed; explicit integration placeholder", basis="New identity: provisional number for catalog completeness; review progression before entering randomizer pools.",
            integration_note="Assign reviewed importer metadata or explicitly replace this held profile before combat eligibility.")
        added += 1
    data["comment"] = "Spawn selection design ratings, 1..10. boss.json spawn_difficulty overrides central data. New reference/placeholder scores stay on integration_hold until reviewed. A rating does not certify an adapter."
    write(difficulty.RATINGS, data)
    print(f"Added {added} rating records; no package generated or installed.")


def export(path):
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.formatting.rule import ColorScaleRule
    from openpyxl.worksheet.datavalidation import DataValidation
    from openpyxl.worksheet.table import Table, TableStyleInfo
    ratings = difficulty.read(difficulty.RATINGS)["entries"]
    policy = difficulty.read(difficulty.POLICY)
    research_path = ROOT / "data/poopreign/difficulty_research.json"
    research = difficulty.read(research_path) if research_path.exists() else {}
    wb = Workbook()
    wb.remove(wb.active)

    def sheet(name, headers, rows):
        ws = wb.create_sheet(name)
        ws.append(headers)
        for row in rows:
            ws.append(row)
        ws.freeze_panes = "C2"
        ws.sheet_view.showGridLines = False
        ws.row_dimensions[1].height = 28
        for cell in ws[1]:
            cell.fill = PatternFill("solid", fgColor="17365D")
            cell.font = Font(color="FFFFFF", bold=True)
        for column in ws.columns:
            key = column[0].value
            width = 60 if key in ("basis", "source_progression", "description", "value", "notes", "community_notes", "source_urls", "research_note", "source_stage_scope", "url", "note") else 38 if key in ("id", "name", "definition", "title") else 21
            ws.column_dimensions[column[0].column_letter].width = width
        for row in ws.iter_rows(min_row=2):
            for cell in row:
                cell.alignment = Alignment(vertical="top", wrap_text=True)
                # A user-entered rationale is literal text, never Excel code.
                if isinstance(cell.value, str) and cell.value.startswith(("=", "+", "-", "@")):
                    cell.data_type = "s"
                if ws.cell(1, cell.column).value == "url" and isinstance(cell.value, str) and cell.value.startswith("https://"):
                    cell.hyperlink = cell.value
                    cell.font = Font(color="0563C1", underline="single")
        if ws.max_row > 1:
            table = Table(displayName=name.replace(" ", "") + "Table", ref=ws.dimensions)
            table.tableStyleInfo = TableStyleInfo(name="TableStyleMedium2", showRowStripes=True)
            ws.add_table(table)
        return ws

    sheet("Read Me", ["topic", "value"], [
        ("Status", "SETUP ONLY. No tests, game launch, regulation build, package generation or installation performed."),
        ("Scale", "1-2 opening/common; 3-4 early-mid; 5-6 midgame; 7-8 late/high tier; 9-10 finale/DLC/endgame."),
        ("Edit", "Edit Ratings, Location Tiers, Map Overrides or Slot Overrides, then run difficulty_workbook.py import --workbook <path>. Export refreshes this view from JSON."),
        ("Authority", "data/poopreign/difficulty_ratings.json and spawn_policy.json. boss.json spawn_difficulty takes precedence; import refuses conflicting inline edits."),
        ("New imports", "Claude and Codex must assign rating, role, progression and rationale during import. sync adds visible provisional scores on integration_hold; no automatic combat approval."),
        ("Risk of Rain 2", "Typical stage, earliest route and director credits are separate. Current online DLC tables can differ from the owner's install. No universal spawn minute. See source_route and source_stage_scope."),
        ("Minecraft", "Common mobs low, rare mobs somewhat higher; Wither and Ender Dragon high."),
        ("TUNG", "Enemy rating 7, weight 3 within eligible areas. Reserved hit successor constrained to rating 6-7. No starter-site exception."),
        ("Granny", "Boss rating 8; health/damage provide the explicit owner-directed exception. No stats changed here."),
        ("Nights", "Night 1: 6-7.5 vanilla Night 1 design anchor. Night 2: 8.5-10 vanilla Nightlord design anchor; actual difficulty is not yet calibrated."),
        ("Locations", "Strict bands. Unknown sites default to open field; record a map/slot override for corrected sites. Shifting Earth geographic bounds and elite labels are provisional."),
        ("Old workbook", "The v8 workbook remains historical composition source material. Accepted ideas moved to the separate custom final Nightlord workbook; their source IDs are excluded from ordinary selection. This workbook manages spawn ratings."),
        ("Rathalos", "Import files remain Claude-owned. A held central reference score is visible until the importer supplies reviewed metadata."),
        ("Nightlords", "Vanilla final fights are general-boss planning rows, pending complete adapters. The 50 accepted v8 ideas are now APPROVED final/day-3 designs in Nightreign_Custom_Nightlords.xlsx, pending the custom_nightlord adapter. Other Night 1/2/POI entries remain separate."),
        ("Activation", "A future universal package rebuild consumes these files. Existing installed choices remain baked and unchanged."),
        ("Online research", "2026-11-01: source facts and player opinions inform editorial ratings. Source Catalog and Row Citations contain clickable links; Research Changes explains revisions."),
        ("Evidence scope", "individual_or_encounter = named subject reviewed; area_context = source route context only, not an individual placement audit; identity_unresolved = provisional; owner_override = preserved owner preference."),
        ("Opinions", "Personal/community samples are not universal consensus. Exclude joke rankings, favorite-boss polls, modded/elite stats, runbacks and edition-only mechanics."),
        ("Rating components", "progression_rating + challenge_adjustment explain the online research pass. The final rating column remains authoritative if you make later manual changes; the historical components do not auto-recalculate it.")])
    rows = []
    for id_, d in sorted(roster().items(), key=lambda item: (item[1].get("source_game", ""), item[0])):
        p = d.get("spawn_difficulty", ratings.get(id_, {}))
        rating = p.get("rating")
        if isinstance(rating, bool) or not isinstance(rating, (int, float)) or not math.isfinite(rating) or not 1 <= rating <= 10:
            raise ValueError("Cannot export an unrated identity; add/review its explicit profile: " + id_)
        row = dict(id=id_, name=d.get("display_name", id_), source_game=d.get("source_game", ""),
                   status=d.get("status", ""), spawnable=bool(d.get("spawnable")),
                   definition=d.get("definition", "data/poopreign/native_roster.json" if d.get("native_assets") else ""),
                   registry_kind=d.get("kind", "unknown"), intended_pools=", ".join(d.get("intended_pools", [])), **p)
        row["integration_note"] = row.get("integration_note") or d.get("universal_exclude_reason") or d.get("integration_reason", "")
        rows.append([row.get(key, "") for key in FIELDS])
    ws = sheet("Ratings", FIELDS, rows)
    from collections import Counter
    kind_counts = Counter(row[FIELDS.index("registry_kind")] for row in rows)
    hold_count = sum(bool(row[FIELDS.index("integration_hold")]) for row in rows)
    sheet("Catalog Coverage", ["topic", "value"], [
        ("Rated rows", len(rows)), ("Unrated rows", 0),
        ("Explicit integration holds", hold_count),
        *[("Registry kind: " + str(k), v) for k, v in sorted(kind_counts.items())],
        ("Coverage scope", "All registry identities plus complete vanilla Nightlord planning rows. Unknown/support reference scores do not establish combat eligibility."),
        ("Import precedence", "boss.json spawn_difficulty takes precedence over the central profile. Incomplete profiles must be reviewed, not silently accepted."),
        ("Current task", "Catalog data generation only; no tests, game launch, native package generation or installation.")])
    end = max(2, ws.max_row)
    ws.conditional_formatting.add(f"E2:E{end}", ColorScaleRule(start_type="num", start_value=1, start_color="63BE7B", mid_type="num", mid_value=5, mid_color="FFEB84", end_type="num", end_value=10, end_color="F8696B"))
    for column, kind, formula1, formula2 in (("E", "decimal", "1", "10"), ("F", "decimal", "0.001", "1000"), ("D", "list", '"enemy,boss"', None), ("I", "list", '"estimated,provisional,owner_directed,source_verified,researched,unrated"', None)):
        validation = DataValidation(type=kind, formula1=formula1, formula2=formula2, operator="between" if kind == "decimal" else None, allow_blank=True)
        validation.errorTitle = "Invalid spawn rating"
        validation.error = "Use the documented range or list."
        validation.showErrorMessage = True
        ws.add_data_validation(validation)
        validation.add(f"{column}2:{column}1048576")
    sheet("Location Tiers", ["location", "min", "max", "target", "description"],
          [[key, *[v[k] for k in ("min", "max", "target", "description")]] for key, v in policy["locations"].items()])
    names = difficulty.read(ROOT / "data/poopreign/map_m60.json")["piece_names"]
    sheet("Map Pieces", ["piece", "name", "location", "notes"], [[key, names.get(key, ""), value, "Edit piece_tiers in spawn_policy.json; reference sheet"] for key, value in policy["piece_tiers"].items()])
    sheet("Map Overrides", ["map", "location"], list(policy.get("map_overrides", {}).items()))
    sheet("Slot Overrides", ["slot", "location"], list(policy.get("slot_overrides", {}).items()))
    sheet("Needs Review", FIELDS, [row for row in rows if row[FIELDS.index("confidence")] in ("provisional", "unrated", "") or row[FIELDS.index("integration_hold")]])
    sheet("Sources", ["topic", "value"], [
        ("Source roster", "data/enemies.json, bosses/*/*/boss.json, data/poopreign/native_roster.json"),
        ("Location identities", "data/poopreign/map_m60.json; local Smithbox NR MapNames aliases"),
        ("Initial progression estimates", "tools/poopreign/initial_difficulty_ratings.py; research revisions in difficulty_research.json. Area-only evidence remains labeled estimated."),
        ("RoR2 source observation", "Local generic/Golemplains director fields plus online director tables. Typical stage and route exceptions recorded separately; complete local version/card resolution remains pending."),
        ("Minecraft official Wither", "https://www.minecraft.net/en-us/article/meet-wither"),
        ("Owner exceptions", "2026-11-01: Minecraft rarity, TUNG favored strong enemy, Granny hard boss, location order and Night targets.")])
    if research:
        sources = research.get("sources", {})
        sheet("Source Catalog", ["source_id", "game", "type", "title", "url", "accessed", "access", "notes"],
              [[key, *[v.get(k, "") for k in ("game", "type", "title", "url", "accessed", "access", "notes")]] for key, v in sources.items()])
        citations = []
        for id_, p in sorted(ratings.items()):
            for ref in p.get("source_refs", []):
                if ref in sources:
                    citations.append([id_, ref, sources[ref]["type"], sources[ref]["url"], p.get("evidence_scope", "")])
        sheet("Row Citations", ["id", "source_id", "type", "url", "evidence_scope"], citations)
        sheet("Research Changes", ["id", "name", "before", "after", "progression_rating", "challenge_adjustment", "note"],
              [[v.get(k, "") for k in ("id", "name", "before", "after", "progression_rating", "challenge_adjustment", "note")] for v in research.get("changes", [])])
        sheet("Research Coverage", ["scope", "rows", "description"],
              [[scope, count, {"individual_or_encounter": "Named source subject reviewed; final number is a design inference.",
                               "area_context": "Online route/area context only. Specific variant not individually verified.",
                               "identity_unresolved": "Numeric source identity unresolved; rating stays provisional.",
                               "owner_override": "Owner preference retained."}.get(scope, "")]
               for scope, count in research.get("coverage", {}).items()])
    wb.save(path)
    print(f"Wrote {path} ({len(rows)} roster rows); no tests or installation.")


def import_workbook(path):
    import math
    from openpyxl import load_workbook
    wb = load_workbook(path, data_only=False)
    data, policy = difficulty.read(difficulty.RATINGS), difficulty.read(difficulty.POLICY)
    defs = roster()
    seen = set()
    for values in wb["Ratings"].iter_rows(min_row=2, values_only=True):
        row = dict(zip(FIELDS, values))
        id_ = row.get("id")
        if not id_:
            continue
        if id_ in seen or id_ not in defs:
            raise ValueError("Duplicate/unknown roster id: " + str(id_))
        seen.add(id_)
        p = {k: row.get(k) for k in EDITABLE if row.get(k) is not None}
        difficulty.profile({"id": id_, "spawn_difficulty": p}, {})
        inline = defs[id_].get("spawn_difficulty")
        if inline and any(inline.get(k, "") != p.get(k, "") for k in EDITABLE):
            raise ValueError("Edit spawn_difficulty in boss.json for inline profile: " + id_)
        if not inline:
            # Spreadsheet edits do not accidentally release import/adapter holds.
            data["entries"][id_] = {**data["entries"].get(id_, {}), **p}
    seen = set()
    for location, minimum, maximum, target, description in wb["Location Tiers"].iter_rows(min_row=2, values_only=True):
        if not location:
            continue
        if location in seen or location not in policy["locations"]:
            raise ValueError("Duplicate/unknown location: " + str(location))
        seen.add(location)
        if not all(isinstance(v, (int, float)) and math.isfinite(v) for v in (minimum, maximum, target)) or not 1 <= minimum <= target <= maximum <= 10:
            raise ValueError("Invalid location band: " + location)
        policy["locations"][location] = dict(min=minimum, max=maximum, target=target, description=description or "")
    for sheet_name, key in (("Map Overrides", "map_overrides"), ("Slot Overrides", "slot_overrides")):
        result = {}
        for slot, location in wb[sheet_name].iter_rows(min_row=2, values_only=True):
            if not slot:
                continue
            if slot in result or location not in policy["locations"]:
                raise ValueError("Duplicate override or unknown location: " + str(slot))
            result[slot] = location
        policy[key] = result
    # All rows are parsed before either authoritative file is written.
    write(difficulty.RATINGS, data)
    write(difficulty.POLICY, policy)
    print("Imported workbook design data; rebuild the universal package later to activate. No tests or installation.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("seed-existing", "sync", "export", "import"))
    parser.add_argument("--workbook", type=Path, default=WORKBOOK)
    args = parser.parse_args()
    if args.command in ("seed-existing", "sync"):
        sync(seed_existing=args.command == "seed-existing")
    elif args.command == "export":
        export(args.workbook)
    else:
        import_workbook(args.workbook)
