"""Export/import themed POI pools and owner boss/encampment decisions.

Planning artifacts only: no assets, runtime pools, regulation or game changes.
"""
import argparse
from collections import defaultdict
import json
import math
from pathlib import Path

import boss_review
import poi_group_specs as specs
import universal_pools as pools
import poi_leaders

ROOT = pools.ROOT
WORKBOOK = ROOT / "docs/Nightreign_POI_Enemy_Groups.xlsx"
CHOICES = ROOT / "data/poopreign/poi_group_choices.json"
OUTPUT = ROOT / "data/poopreign/poi_groups.json"
DECISIONS = {"assign_boss": "Assign a boss", "bossless_encampment": "Bossless encampment"}
SUMMON_ONLY = {
    "minecraft.vex": "minecraft.evoker", "minecraft.end_crystal": "minecraft.ender_dragon",
    "valheim.tentaroot": "valheim.elder", "ds3.angel": "ds3.angel_pilgrim",
    "minecraft.impact": None,
    "ds2.lookingglassphantomugs": "ds2.lookingglassknight",
    "ds2.lookingglassphantomhalberd": "ds2.lookingglassknight",
}


def write(path, value):
    path.write_text(json.dumps(value, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def inventory():
    defs = pools.definitions()
    review = pools.read(boss_review.POLICY)["review"]["resolved_choices"]
    rare = pools.read(ROOT / "data/poopreign/rare_enemies.json")
    rare_ids = {x for e in rare["entries"] for x in [e["registry"], *e.get("aliases", [])]}
    exceptions = pools.read(ROOT / "data/poopreign/enemy_placement_exceptions.json")
    parents = {child for d in defs.values() for child in boss_review.child_ids(d)}
    enemies = {}
    for id_, d in defs.items():
        if (d.get("origin") != "import" or boss_review.excluded(d) or id_ in rare_ids or id_ in SUMMON_ONLY
                or id_ in exceptions["not_ordinary_enemies"]):
            continue
        if d.get("encounter_role") in ("support", "summon", "phase"):
            continue
        # Ordinary source species can be both normal enemies and boss summons
        # (e.g. Beetle Guard). They keep their existing independent registry
        # definition; boss-owned phase/companion identities never become votes.
        if d.get("kind") != "enemy" and (id_ in parents or "enemy" not in review.get(id_, {}).get("roles", [])):
            continue
        if d.get("equivalent_to") and not d.get("authored_only"):
            continue
        enemies[id_] = d
    return defs, review, rare, enemies


def actor(id_, defs):
    d = defs[id_]
    members = boss_review.closure(id_, defs)
    blockers = [x + ": " + defs.get(x, {}).get("status", "MISSING") for x in members
                if defs.get(x, {}).get("status") not in boss_review.AVAILABLE]
    if not d.get("spawnable"):
        blockers.append("Not independently spawnable: " + id_)
    return dict(id=id_, name=d.get("display_name", id_),
                game=boss_review.game_group(d.get("source_game", "Unknown")),
                status=d.get("status", "UNKNOWN"), roster_available=not blockers,
                blockers=blockers, source=d.get("source", d.get("source_actor", {})),
                dependencies=[x for x in members if x != id_])


def build(choices):
    defs, review, rare, enemy_defs = inventory()
    exceptions = pools.read(ROOT / "data/poopreign/enemy_placement_exceptions.json")
    reserve_ids = set(exceptions["pre_night_reserves"])
    leader_policy = poi_leaders.policy()
    leader_actor_ids = {a["id"] for r in leader_policy["groups"].values() for a in r["actors"]}
    removed_actor_ids = {id_ for g in leader_policy["removed_groups"].values() for id_ in g["enemy_ids"]}
    groups, memberships, assigned_enemies, assigned_bosses = [], [], set(), set()
    ids = [g["id"] for g in specs.GROUPS]
    if len(ids) != len(set(ids)):
        raise ValueError("Duplicate POI group ID")
    if set(choices) - set(ids):
        raise ValueError("Unknown saved POI group choices; preserve/reconcile before refreshing")
    for spec in specs.GROUPS:
        enemies, bosses, owned = [], [], {}
        for id_ in spec["enemy_ids"]:
            if id_ in reserve_ids:
                raise ValueError("Pre-night-only actor cannot be a POI guard: " + id_)
            if id_ not in enemy_defs:
                raise ValueError("Not an approved ordinary enemy type: " + id_)
            a = actor(id_, defs)
            if a["game"] not in spec["allowed_games"]:
                raise ValueError("Enemy source is outside this explicit theme: " + id_)
            enemies.append(a)
            assigned_enemies.add(id_)
            memberships.append(dict(group=spec["id"], area=spec["area"], **a))
        for id_ in spec["boss_review_ids"]:
            if "poi_boss" not in review[id_]["roles"]:
                raise ValueError("Owner did not select this POI boss: " + id_)
            a = actor(id_, defs)
            if a["game"] not in spec["allowed_games"]:
                raise ValueError("Boss source is outside this explicit theme: " + id_)
            a["owner_notes"] = review[id_]["notes"]
            a["construction_requirements"] = spec["boss_requirements"].get(id_, [])
            if a["construction_requirements"]:
                a["blockers"] += a["construction_requirements"]
                a["roster_available"] = False
            bosses.append(a)
            assigned_bosses.add(id_)
        chosen = choices.get(spec["id"], {})
        recipe = leader_policy["groups"].get(spec["id"])
        if recipe and chosen.get("placement") != "bossless_encampment":
            bosses.append(poi_leaders.describe(recipe, defs))
        for a in [*enemies, *bosses]:
            for id_ in a["dependencies"]:
                owned[id_] = actor(id_, defs)
            for child, parent in SUMMON_ONLY.items():
                if parent == a["id"] and child in defs:
                    owned[child] = actor(child, defs)
        placement = "boss_poi" if bosses else chosen.get("placement") or "needs_owner_decision"
        if recipe and recipe.get("scope") == "castle_only":
            placement = "castle_only"
        if bosses and chosen.get("placement") and not recipe:
            raise ValueError("A prior unmatched-group choice now conflicts with an assigned boss: " + spec["id"])
        ready_enemies = [a for a in enemies if a["roster_available"]]
        ready_bosses = [a for a in bosses if a["roster_available"]]
        if bosses:
            state = ("Matched roster" if ready_enemies and ready_bosses and not spec["missing_enemies"] else
                     "Assigned boss held" if not ready_bosses else "Assigned boss needs source enemies")
        elif placement == "bossless_encampment":
            state = "Bossless encampment chosen" if ready_enemies else "Bossless encampment chosen; enemies held"
        else:
            state = "Needs boss or encampment choice" if ready_enemies else "Future group; enemies held"
        if placement == "castle_only":
            state = "Castle-only theme and leader; excluded from ordinary POIs"
        groups.append(dict(**spec, enemies=enemies, boss_options=bosses,
            enemy_pool_id=spec["id"].replace("poi_group.", "poi_pool."),
            enemy_sources=sorted({a["game"] for a in enemies}),
            source_games=sorted({a["game"] for a in [*enemies, *bosses]}),
            boss_owned_actors=list(owned.values()), placement=placement, state=state,
            owner_boss_idea=chosen.get("boss_idea", ""), owner_notes=chosen.get("notes", ""),
            boss_required=placement != "bossless_encampment",
            enemy_types_are_alternatives_not_counts=True, runtime_enabled=False))
    expected_bosses = {k for k, r in review.items() if "poi_boss" in r["roles"]}
    unassigned_review_bosses=set(leader_policy.get("unassigned_review_bosses",{}))
    if assigned_bosses | unassigned_review_bosses != expected_bosses:
        raise ValueError("POI boss review coverage mismatch: " + str(expected_bosses ^ assigned_bosses))
    unassigned = [actor(k, defs) for k in sorted(set(enemy_defs) - assigned_enemies - reserve_ids - leader_actor_ids - removed_actor_ids)]
    if any(a["roster_available"] for a in unassigned):
        raise ValueError("Available enemies missing a source-area group: " + ", ".join(a["id"] for a in unassigned if a["roster_available"]))
    # Paused 2D fights and planned imports retain the owner's enemy-role default
    # without pretending there are usable 3D bodies or resuming their pipelines.
    for k, r in review.items():
        if r["roles"] == ["enemy"] and k not in defs:
            unassigned.append(dict(id=k, name=r["name"], game=r["game"], status=r["readiness"],
                                   roster_available=False, blockers=[r["readiness"]]))
    wave_reserves = [dict(**actor(k, defs), **r) for k, r in exceptions["pre_night_reserves"].items()]
    boss_corrections = [dict(id=k, name=review[k]["name"], roles=review[k]["roles"], reason=reason,
                            source_registry_ids=review[k]["source_registry_ids"],
                            selection_alias_of=review[k].get("selection_alias_of", ""))
                        for k, reason in exceptions["not_ordinary_enemies"].items() if k in review]
    groups.sort(key=lambda g: g["area"].casefold())
    preserved = [dict(id=k, name=r["name"], game=r["game"], role="Existing boss/encounter",
                      note="Keep existing role, placement and source composition")
                 for k, r in review.items() if "preserve_vanilla" in r.get("roles", [])]
    aliases = {r["ID"]: r["Name"] for r in pools.read(ROOT / "tools/smithbox/Assets/Aliases/NR/Characters.json")}
    for k, d in defs.items():
        if k.startswith("native.") and d.get("kind") == "enemy":
            preserved.append(dict(id=k, name=aliases.get(d["spawn"]["model"], d["display_name"]),
                                  game="Elden Ring / Nightreign", role="Existing ordinary enemy",
                                  note="Native base placement retained; not injected into imported families. The explicit global rare TUNG rule is the only overlay described here."))
    authored = [e for e in pools.read(ROOT / "data/poopreign/custom_nightlords.json")["entries"] if e.get("placement") == "poi"]
    return dict(schema=2, status="consolidated_theme_pools_for_owner_review", runtime_enabled=False,
                policy=dict(reuse_existing_enemy_positions=True, equalize_type_counts=False,
                            selected_bosses_only=True, same_game_and_area=False,
                            cross_game_matching="Explicit shared visual/combat themes authorized by owner; never random cross-game padding",
                            unmatched_group_choices=list(DECISIONS),
                            source_variants="Source identities stay intact; shared theme pools do not claim these crossovers occurred in the original games.",
                            rare_enemy_exception="data/poopreign/rare_enemies.json"),
                groups=groups, unplaced_held=unassigned,
                leader_recipes=leader_policy["groups"], removed_groups=leader_policy["removed_groups"],
                unassigned_review_bosses=leader_policy.get("unassigned_review_bosses",{}),
                pre_night_reserves=wave_reserves, boss_corrections=boss_corrections,
                memberships=memberships, vanilla_preserved=preserved,
                authored_poi_encounters=authored, rare_enemies=rare,
                sources=specs.SOURCES)


def load_workbook_choices(path):
    from openpyxl import load_workbook
    wb = load_workbook(path, read_only=True, data_only=False)
    try:
        ws = wb["Needs a boss"]
        headers = next(ws.iter_rows(values_only=True))
        columns = {name: i for i, name in enumerate(headers)}
        fields = ["Group ID", "Your placement choice", "Your boss idea", "Your notes"]
        if any(f not in columns for f in fields):
            raise ValueError("Needs a boss sheet headers changed")
        known = {g["id"] for g in specs.GROUPS if not g["boss_review_ids"]}
        seen, choices = set(), {}
        for cells in ws.iter_rows(min_row=2, values_only=True):
            id_, placement, idea, note = [cells[columns[f]] for f in fields]
            if id_ in poi_leaders.policy()["removed_groups"]:
                continue  # Explicit owner removal; the previous workbook was backed up.
            if id_ not in known or id_ in seen:
                raise ValueError("Unknown/duplicate group row: " + str(id_))
            seen.add(id_)
            placement = "" if placement is None else str(placement).strip()
            match = next((k for k, v in DECISIONS.items() if v.casefold() == placement.casefold()), "")
            if placement and not match:
                raise ValueError("Choose Assign a boss, Bossless encampment, or blank: " + str(id_))
            if any(v is not None and not isinstance(v, str) for v in [idea, note]):
                raise ValueError("Boss ideas and notes must be text")
            if match or idea or note:
                choices[id_] = dict(placement=match, boss_idea=idea or "", notes=note or "")
        if seen != known:
            previous={g["id"] for g in pools.read(OUTPUT)["groups"]} if OUTPUT.exists() else set()
            authored=poi_leaders.policy()["groups"]
            missing=known-seen
            if seen-known or any(k in previous or k not in authored for k in missing):
                raise ValueError("Unmatched group rows were removed; reconcile before importing")
            for k in missing:
                choices[k]=dict(placement="assign_boss",boss_idea=authored[k]["name"],notes=authored[k]["owner_notes"])
        return choices
    finally:
        wb.close()


def export(data, choices, path=WORKBOOK):
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.worksheet.datavalidation import DataValidation
    from openpyxl.worksheet.table import Table, TableStyleInfo
    wb = Workbook()
    wb.remove(wb.active)

    def sheet(name, headers, rows, editable=()):
        ws = wb.create_sheet(name)
        ws.append(headers)
        for row in rows:
            ws.append(row)
        ws.freeze_panes = "C2"
        ws.sheet_view.showGridLines = False
        for c in ws[1]:
            c.fill = PatternFill("solid", fgColor="243B53")
            c.font = Font(color="FFFFFF", bold=True)
        for column in ws.columns:
            label = column[0].value
            width = 24 if label in ("Game", "State", "Placement", "Your placement choice", "Import status") else 48
            if label in ("Notes", "Guidance", "Enemy options", "Held enemies", "Your notes", "Your boss idea", "Boss-owned actors", "Missing source enemies"):
                width = 66
            ws.column_dimensions[column[0].column_letter].width = width
        for cells in ws.iter_rows(min_row=2):
            lines = 1
            for c in cells:
                c.alignment = Alignment(vertical="top", wrap_text=True)
                if isinstance(c.value, str):
                    c.data_type = "s"
                if ws.cell(1, c.column).value in editable:
                    c.fill = PatternFill("solid", fgColor="FFF2CC")
                width = ws.column_dimensions[c.column_letter].width
                lines = max(lines, sum(max(1, math.ceil(len(line) / max(12, width - 3)))
                                       for line in str(c.value or "").split("\n")))
            ws.row_dimensions[cells[0].row].height = min(180, max(30, lines * 15 + 8))
        if ws.max_row > 1:
            table = Table(displayName=name.replace(" ", "") + "Table", ref=ws.dimensions)
            table.tableStyleInfo = TableStyleInfo(name="TableStyleMedium2", showRowStripes=True)
            ws.add_table(table)
        return ws

    def names(items, available=None):
        return "; ".join(a["name"] for a in items if available is None or a["roster_available"] == available) or "—"

    groups = data["groups"]
    sheet("Start here", ["Topic", "Guidance"], [
        ["POI rosters", "One row per broad theme pool. Similar areas are merged; bosses may share a visually/combat-compatible enemy pool across games. Boss options are alternatives, not an automatic duo."],
        ["Needs a boss", "For every family without a boss, choose Assign a boss or Bossless encampment. Add a boss idea and notes as needed. Bossless encampment resolves the decision without a boss; blank leaves it open."],
        ["Enemy types", "Enemy options are possible types, not counts or an instruction to spawn all of them. Reuse existing spawn locations and their physical clearance. No effort to equalize group size/variety; one-type camps are valid."],
        ["Thematic grouping", "Source areas are guides, not hard walls. Owner-authorized examples: Burg + Parish + Ogres, village + mansion, and Rotten + Bonemass using the same swamp pool. Crossovers have explicit visual/combat themes; this is not a random cross-game pool."],
        ["Cut one-type rows", "Long-arm Centipede, Ravenous Crystal Lizard and the paired Pilgrim/Angel contract are pre-night reserves. Endermen keep their theme with three elite leaders at 1.5x HP. Void Incursion was removed by the owner."],
        ["Boss corrections", "Putrescent Knight, Commander Gaius and God-Devouring Serpent are FIELD BOSSES, not ordinary enemies. Margit is the existing vanilla NIGHT 1 fight; its imported copy is not an enemy or duplicate vote. See Boss corrections."],
        ["Matched but held", "A borrowed guard pool does not repair an incomplete boss import or its source mechanics. Boss requirements lists remaining per-boss details such as Capra's two dogs; those requirements do not block other leaders using the same pool."],
        ["Bossless camps", "Bossless encampment means this source family can populate ordinary camps without a boss. It does not promote a strong ordinary enemy to leader or create boss rewards."],
        ["Technical status", "Available means the source registry contract exists, not a gameplay certification. PARTIAL/SHELVED/PLANNED and paused 2D content stay held. This workbook does not install the new POI system."],
        ["Vanilla", "Unfilled vanilla boss entries retain their roles. Native ordinary base placements are retained, with the explicit global rare TUNG exception. Vanilla unchanged is a reference list, not new imported leader assignments."],
        ["TUNG exception", "TUNG is globally super-rare across compatible ordinary enemy slots: separate 1-in-10,000 roll, independent of game/area/rating. Never a POI boss or routine group member. One base HP; existing first-hit replacement remains. See Global rare."],
        ["MHW", "MHW is included in scope. The owner's monsters were all assigned field/night roles; there are no selected MHW POI bosses or ordinary small-monster imports. No MHW creatures are silently repurposed."],
        ["Summons", "Boss-owned companions, phases and summons stay attached to their source parent. Vexes, roots, Angels and impact actors are not ordinary free-standing options. Ordinary species that also appear as summons keep their independent source identity."],
        ["Other designs", "The 50-Fuling Silly Goblin Time recipe now leads the Fuling camp, with its formation/count unchanged. The separate 500-Fuling Nightlord is unchanged. The authored 50-Taurus rare POI remains separate."],
        ["Review workflow", "Save your changes on Needs a boss and tell Codex. The importer stores your choices and exact text by Group ID. It never activates a boss from an unvalidated text idea."],
    ])
    sheet("POI rosters", ["Enemy sources", "Theme / pool", "Enemy options", "POI boss options", "Held enemies", "Held bosses",
                           "Boss-owned actors", "Missing source enemies", "State", "Placement", "Notes", "Group ID", "Global rare visitor"],
          [[" / ".join(g["enemy_sources"]), g["area"], names(g["enemies"], True), names(g["boss_options"], True),
            names(g["enemies"], False), names(g["boss_options"], False), names(g["boss_owned_actors"]),
            "; ".join(g["missing_enemies"]) or "—", g["state"],
            "Castle only" if g["placement"] == "castle_only" else DECISIONS.get(g["placement"], "Selected boss POI" if g["boss_options"] else "Needs your choice"),
            g["notes"], g["id"], "TUNG — separate 1-in-10,000 enemy-slot roll"] for g in groups])
    ws = sheet("Needs a boss", ["Enemy sources", "Theme / pool", "Enemy options", "Your placement choice", "Your boss idea", "Your notes", "Held enemies", "State", "Group ID"],
               [[" / ".join(g["enemy_sources"]), g["area"], names(g["enemies"], True),
                 DECISIONS.get(choices.get(g["id"], {}).get("placement"), ""),
                 choices.get(g["id"], {}).get("boss_idea", ""), choices.get(g["id"], {}).get("notes", ""),
                 names(g["enemies"], False), g["state"], g["id"]] for g in groups if not g["boss_review_ids"]],
               editable=("Your placement choice", "Your boss idea", "Your notes"))
    validation = DataValidation(type="list", formula1='"Assign a boss,Bossless encampment"', allow_blank=True)
    validation.errorTitle = "Choose a placement"
    validation.error = "Choose Assign a boss, Bossless encampment, or leave blank."
    validation.showErrorMessage = True
    validation.errorStyle = "stop"
    ws.add_data_validation(validation)
    validation.add(f"D2:D{ws.max_row}")
    ws.column_dimensions["I"].hidden = True
    sheet("Boss requirements", ["Enemy sources", "Theme / pool", "POI boss options", "Held bosses", "Boss-owned actors", "Remaining requirements", "Notes", "Group ID"],
          [[g["game"], g["area"], names(g["boss_options"], True), names(g["boss_options"], False),
            names(g["boss_owned_actors"]), "; ".join([*g["missing_enemies"],
                *[r for a in g["boss_options"] for r in a.get("construction_requirements", [])]])
                or "No ordinary creatures available", g["notes"], g["id"]]
           for g in groups if g["boss_options"] and (not g["enemies"] or g["missing_enemies"] or g["boss_requirements"])])
    sheet("Pre-night reserves", ["Enemy", "Game", "Intended wave themes", "Automatic source actors", "Import status", "Notes", "Registry ID"],
          [[a["name"], a["game"], a["wave_themes"], "; ".join(a["dependencies"]), a["status"],
            a["reason"] + " Reserved wave option; no POI family or automatic extra wave counts.", a["id"]]
           for a in data["pre_night_reserves"]])
    sheet("Boss corrections", ["Boss", "Placement", "Reason", "Registry ID", "Shared encounter reference"],
          [[a["name"], ", ".join(boss_review.ROLE_LABELS[r] for r in a["roles"]), a["reason"], a["id"], a["selection_alias_of"]]
           for a in data["boss_corrections"]])
    sheet("Enemy membership", ["Game", "Theme / pool", "Enemy", "Import status", "Available roster", "Automatic source dependencies", "Registry ID", "Group ID"],
          [[m["game"], m["area"], m["name"], m["status"], "Yes" if m["roster_available"] else "Held",
            "; ".join(m["dependencies"]), m["id"], m["group"]] for m in data["memberships"]])
    defs, review, _rare, _enemies = inventory()
    boss_groups = defaultdict(list)
    for g in groups:
        for a in g["boss_options"]:
            boss_groups[a["id"]].append(g["area"])
    sheet("Selected POI bosses", ["Game", "Boss", "Import status", "Source areas", "Owner notes", "Registry ID"],
          [[r["game"], r["name"], defs[k]["status"], "; ".join(boss_groups[k]), r["notes"], k]
           for k, r in review.items() if "poi_boss" in r["roles"]])
    sheet("Owner leader recipes", ["Theme / pool", "Leader", "Composition", "Scope", "Owner notes", "Recipe ID"],
          [[next(g["area"] for g in groups if g["id"] == key), r["name"],
            "; ".join(str(a["count"])+" x "+defs[a["id"]]["display_name"]+
                      (" ("+str(a["hp_multiplier"])+"x HP)" if "hp_multiplier" in a else "") for a in r["actors"]),
            r.get("scope", "poi"), r["owner_notes"], r["id"]] for key, r in data["leader_recipes"].items()])
    sheet("Removed themes", ["Theme ID", "Former enemy types", "Reason"],
          [[key, "; ".join(defs[id_]["display_name"] for id_ in r["enemy_ids"]), r["reason"]]
           for key, r in data["removed_groups"].items()])
    sheet("Unassigned leaders", ["Boss", "Import status", "Reason", "Registry ID"],
          [[defs[key]["display_name"],defs[key]["status"],reason,key] for key,reason in data.get("unassigned_review_bosses",{}).items()])
    sheet("Unavailable imports", ["Game", "Enemy", "Import status", "Notes", "Registry ID"],
          [[a["game"], a["name"], a["status"], "; ".join(a["blockers"]), a["id"]] for a in data["unplaced_held"]])
    sheet("Vanilla unchanged", ["Game", "Enemy or encounter", "Existing role", "Notes", "Registry ID"],
          [[a["game"], a["name"], a["role"], a["note"], a["id"]] for a in data["vanilla_preserved"]])
    manifest = ROOT / "data/poopreign/native_manifest.json"
    rare_installed = manifest.exists() and "data/poopreign/rare_enemies.json" in pools.read(manifest).get("registry_files", {})
    sheet("Global rare", ["Enemy", "Chance per enemy slot", "Eligible places", "Boss replacement?", "HP", "State", "Notes"],
          [["Tung Tung Tung Sahur", "1 in 10,000 (0.01%)", "Any compatible ordinary hostile enemy location, across every game/area family, including POIs/camps/fields/night waves",
            "No", 1, "Policy present in installed package" if rare_installed else "Configured for next native package build",
            data["rare_enemies"]["entries"][0]["notes"]]])
    sheet("Authored POIs", ["Encounter", "Composition", "Status", "Notes", "Registry ID"],
          [[e["name"], e.get("description", ""), e["status"], "Existing authored recipe; separate from ordinary source-area rosters. Exact counts preserved.", e["id"]]
           for e in data["authored_poi_encounters"]])
    games = sorted({game for g in groups for game in g["source_games"]} | {"Elden Ring / Nightreign", "Monster Hunter: World", "Bloodborne", "Hollow Knight", "TUNG"})
    sheet("Game overview", ["Game", "Area families", "Selected POI bosses", "Needs boss or camp", "Notes"],
          [[game, sum(game in g["source_games"] for g in groups), len({a["id"] for g in groups for a in g["boss_options"] if a["game"] == game}),
            sum(game in g["source_games"] and not g["boss_options"] and g["placement"] != "bossless_encampment" for g in groups),
            "MHW monsters retain chosen field/night roles; no small-monster/POI roster" if game == "Monster Hunter: World" else
            "Unavailable imports; not added to current 3D groups" if game in ("Bloodborne", "Hollow Knight") else
            "Global super-rare exception, not a themed normal group" if game == "TUNG" else
            "Serpent/Gaius/Putrescent are field bosses; Margit is vanilla Night 1. Native baseline remains separate." if game == "Elden Ring / Nightreign" else ""] for game in games])
    ws = sheet("Sources", ["Source key", "Title", "Path or URL", "Notes"],
               [[k, s["title"], s.get("url", s.get("path", "")), s["note"]] for k, s in data["sources"].items()])
    for row in ws.iter_rows(min_row=2):
        if str(row[2].value).startswith("https://"):
            row[2].hyperlink = row[2].value
            row[2].font = Font(color="0563C1", underline="single")
    wb.active = 1
    wb.save(path)


def markdown(data):
    lines = ["# Consolidated POI theme pools", "",
             f"Reduced from 67 area rows to **{len(data['groups'])} broad theme pools**. **{sum(not g['boss_options'] for g in data['groups'])}** still need a boss-or-encampment decision.",
             "Review `docs/Nightreign_POI_Enemy_Groups.xlsx`: **POI rosters** shows enemy options and boss alternatives. On **Needs a boss**, choose **Assign a boss** or **Bossless encampment**, then write your idea/notes.",
             "Source areas are guides, not hard boundaries. Explicit visual/combat themes permit shared pools across games. These are gameplay designs, not claims about original-game placements. Possible enemy types are alternatives, not counts; held imports remain held.",
             "Putrescent Knight, Commander Gaius and God-Devouring Serpent are field bosses. Margit uses the existing vanilla Night 1 fight; the imported copy is neither an enemy nor a duplicate Night vote.",
             "TUNG is a separate global 1-in-10,000 roll per compatible ordinary enemy slot, independent of all game/area families. It is not a POI boss or an ordinary weighted group member.", ""]
    lines += ["Owner leader choices: six new POI leader recipes; Pontiff/Frozen Court is castle-only; Void Incursion is removed. There are 19 POI themes plus the castle-only Frozen Court reference. See POI_LEADER_CHOICES.md and WORLD_ENEMY_SPAWNING.md.", ""]

    def fmt(actors):
        return ", ".join(a["name"] + (" [HELD]" if not a["roster_available"] else "") for a in actors) or "—"

    lines += ["| Theme / shared pool | Possible enemy types | POI boss alternatives |", "| --- | --- | --- |"]
    for g in data["groups"]:
        boss = fmt(g["boss_options"]) if g["boss_options"] else "Bossless encampment chosen" if g["placement"] == "bossless_encampment" else "**Your boss idea OR bossless encampment**"
        if g["placement"] == "castle_only":
            boss += " [CASTLE ONLY]"
        lines.append("| " + " | ".join(x.replace("|", "\\|") for x in [g["area"], fmt(g["enemies"]), boss]) + " |")
    lines += ["", "## Reserved for pre-night waves", ""]
    for a in data["pre_night_reserves"]:
        lines.append(f"- **{a['name']}**: {a['reason']} Target themes: {a['wave_themes']}.")
    lines += ["", "## Remaining notes", "",
              "Boss alternatives share the listed pool; they are not automatic simultaneous fights. The Rotten and Bonemass use exactly the same swamp pool. Both Ogre variants appear in one mixed garrison rather than repeated Ogre-only POIs.",
              "Capra still needs its two dogs, a requirement of that boss variant only. Borrowed guards do not repair held boss imports such as Nito or Sif. MHW monsters keep their field/night roles; unavailable Bloodborne, paused Hollow Knight and shelved actors remain held.",
              "The original workbooks are backed up. The 50-Fuling recipe now leads the Fuling camp; its separate 500-Fuling Nightlord is unchanged. Void Incursion is removed from daytime themes. See WORLD_ENEMY_SPAWNING.md for installed runtime status.",
              "", "## Source identity references", "",
              "References document actor origins and import status; the current shared-pool affiliations are the owner's authorized thematic design.", ""]
    for s in data["sources"].values():
        if s.get("url"):
            lines.append(f"- [{s['title']}]({s['url']}) — {s['note']}")
    (ROOT / "docs/POI_ENEMY_GROUPS.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("export", "import"))
    parser.add_argument("--refresh", action="store_true")
    args = parser.parse_args()
    choices = pools.read(CHOICES).get("entries", {}) if CHOICES.exists() else {}
    if args.command == "import" or WORKBOOK.exists():
        if args.command == "export" and not args.refresh:
            parser.error("Workbook exists; --refresh preserves its owner choices and notes")
        choices = load_workbook_choices(WORKBOOK)
    data = build(choices)
    if args.command == "import":
        write(CHOICES, dict(schema=1, entries=choices))
    else:
        export(data, choices)
    write(OUTPUT, data)
    markdown(data)
    print(f"{len(data['groups'])} theme pools; {sum(not g['boss_options'] for g in data['groups'])} unmatched pools with boss-or-encampment choices; 26 selected POI boss identities covered.")
    print(WORKBOOK)
    print("Planning only; no installed files or source-game import assets changed.")


if __name__ == "__main__":
    main()
