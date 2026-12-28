"""Boss selection inventory only. Never builds/installs or changes runtime pools.

Export a readable checklist and workbook, then import encounter types and notes.
Later phases/helpers are references; native stat variants share a review row.
"""
import argparse
from collections import Counter, defaultdict
import hashlib
import json
from pathlib import Path
import re
import sys

import universal_pools as pools

ROOT = Path(__file__).resolve().parents[2]
POLICY = ROOT / "data/poopreign/encounter_rework.json"
WORKBOOK = ROOT / "docs/Nightreign_Boss_Field_Review.xlsx"
CHECKLIST = ROOT / "docs/BOSS_FIELD_REVIEW.md"
AVAILABLE = {"PLAYABLE", "EXISTING", "IMPLEMENTED_PENDING_USER_TEST", "COMPLETE"}
CHOICES = {"nightboss": "Nightboss", "field_boss": "Field boss", "poi_boss": "POI boss"}
ROLE_LABELS = {**CHOICES, "night1": "Night 1", "night2": "Night 2", "nightlord": "Nightlord",
               "enemy": "Enemy", "preserve_vanilla": "Keep vanilla"}
# Named components in the local character aliases, not independent boss fights.
REFERENCE_ONLY_NATIVE = {
    "c2150", "c3160", "c4363", "c4481", "c4801", "c4960",
    "c7711", "c7712", "c7810", "c7931", "c7932",
}


def excluded(d):
    return d.get("source_game", "").casefold() == "helldivers 2" or d["id"].startswith("hd2.")


def game_group(game):
    if game == "Nightreign" or game.startswith("Elden Ring"):
        return "Elden Ring / Nightreign"
    if game == "Dark Souls Remastered":
        return "Dark Souls 1"
    return game


def child_ids(d):
    return [x for x in [d.get("successor", {}).get("id"),
                        *[c["id"] for c in d.get("companions", [])]] if x]


def closure(id_, defs):
    seen, pending = set(), [id_]
    while pending:
        member = pending.pop()
        if member not in seen:
            seen.add(member)
            pending.extend(child_ids(defs.get(member, {})))
    return sorted(seen)


def build_inventory(root=ROOT):
    defs = {k: v for k, v in pools.definitions(root).items() if not excluded(v)}
    aliases = {}
    for game in ("ER", "NR"):
        path = root / f"tools/smithbox/Assets/Aliases/{game}/Characters.json"
        if path.exists():
            aliases.update({r["ID"]: r["Name"] for r in pools.read(path)})

    def name(d):
        return re.sub(r"\bc\d{4}\b", lambda m: aliases.get(m[0], m[0]),
                      d.get("display_name", d["id"]))

    def game(d):
        # Native crossover bodies retain their original game's grouping.
        model = d.get("spawn", {}).get("model", d.get("model", ""))
        if d.get("native_assets") and re.fullmatch(r"c7[789]\d\d", model):
            return {"7": "Dark Souls 1", "8": "Dark Souls II", "9": "Dark Souls III"}[model[2]]
        return game_group(d.get("source_game", "Unknown"))

    parents = defaultdict(set)
    for id_, d in defs.items():
        for child in child_ids(d):
            parents[child].add(id_)
    rows, handled, related = [], set(), defaultdict(set)

    def append(key, title, game_, type_, roots, note="", status=None, members=None):
        members = sorted(set(members or [m for r in roots for m in closure(r, defs)]))
        statuses = sorted({defs[m].get("status", "UNKNOWN") for m in members if m in defs})
        reasons = sorted({defs[m]["universal_exclude_reason"] for m in members
                          if m in defs and defs[m].get("universal_exclude_reason")})
        if status is None:
            # spawnable=False deliberately hides later phases/companions from
            # independent selection; it does not make their parent unavailable.
            ready = (all(r in defs and defs[r].get("spawnable") for r in roots)
                     and all(m in defs and defs[m].get("status") in AVAILABLE for m in members))
            status = "Registered; gameplay/placement checks still apply" if ready else "Held / incomplete / planned"
        rows.append(dict(key=key, name=title, game=game_, type=type_, status=status,
                         roots=sorted(roots), members=members,
                         includes="; ".join(sorted({name(defs[m]) for m in members if m in defs})),
                         registry_status=", ".join(statuses),
                         notes="; ".join(x for x in [note, *reasons] if x)))
        handled.update(roots)
        for m in members:
            related[m].add(key)

    # Native contracts are real multi-actor fights, not one vote per body or stat row.
    families = defaultdict(list)
    for id_, d in defs.items():
        if id_.startswith("native.encounter.") and d.get("encounter_role", "combat") == "combat":
            members = closure(id_, defs)
            signature = tuple(sorted(Counter(defs[m].get("spawn", {}).get("model", m)
                                             for m in members if m in defs).items()))
            families[(game(d), name(d), signature)].append(id_)
    covered_models = set()
    for (game_, title, signature), roots in sorted(families.items()):
        digest = hashlib.sha256(json.dumps([game_, title, signature], ensure_ascii=True).encode()).hexdigest()[:16]
        append("review.native." + digest, title, game_, "Native encounter", roots,
               f"{len(roots)} source contract variant(s); same named composition shares this choice. "
               "Different duos/groups keep separate choices.")
        covered_models.update(model for model, _ in signature)

    # Explicit whole-fight menu identities are clearer than their separate bodies.
    path = root / "data/poopreign/vanilla_nightlord_bosses.json"
    if path.exists():
        for d in pools.read(path)["entries"]:
            if excluded(d):
                continue
            members = sorted({x for x in [*d.get("source_registry_ids", []), *d.get("portable_bodies", [])]
                              if x in defs})
            append(d["id"], d["display_name"], game_group(d["source_game"]),
                   "Vanilla Nightlord identity", [],
                   "Existing Nightlord identity; no new group assigned. Portable bodies may work in authored "
                   "fights; full original arena/phase mechanics are not certified by this row.",
                   status=d.get("integration_status", d["status"]), members=members)
            rows[-1]["registry_status"] = d["status"]
            covered_models.update(defs[m].get("spawn", {}).get("model") for m in members)

    for id_, d in sorted(defs.items()):
        if d.get("kind") not in ("boss", "miniboss") or id_ in handled:
            continue
        if parents[id_] or d.get("encounter_role") in ("phase", "support") and not id_.startswith("native.c"):
            continue
        if id_.startswith("native.nightlord."):
            continue
        if d.get("equivalent_to") and not d.get("authored_only"):
            continue
        target = defs.get(d.get("equivalent_to"), {})
        if (target and d.get("spawn") == target.get("spawn") and
                child_ids(d) == child_ids(target)):
            continue
        model = d.get("spawn", {}).get("model", d.get("model"))
        if id_.startswith(("nr.", "native.c")):
            if model in covered_models or model in REFERENCE_ONLY_NATIVE:
                continue
            append(id_, name(d), game(d), "Native body only", [id_],
                   "Body inventory only; may be a helper or mounted component. "
                   "An independent complete encounter must be confirmed.",
                   status="Body only; encounter review required")
            covered_models.add(model)
        else:
            if d.get("spawnable") is False and d.get("status") in AVAILABLE:
                continue  # Runtime-only helpers such as Darklurker's clone.
            append(id_, name(d), game(d), "Imported " + d["kind"], [id_],
                   "Original-source version; kept separate from native reworked versions."
                   if game(d) == "Elden Ring / Nightreign" else "")

    # Known owner-requested MHW roster entries can be absent from the registry.
    sys.path.insert(0, str(root / "tools/mhw"))
    try:
        import mhw_roster
        for key, title, _em, _game_id, _dst, _dlc in mhw_roster.ROSTER:
            id_ = "mhw." + key
            if id_ not in defs:
                append(id_, title, "Monster Hunter: World", "Planned MHW roster", [],
                       "In the owner's MHW roster but no registered boss definition. "
                       "See MHW_IMPORT_PROGRESS.md; selecting it does not make it available.",
                       status="Not registered / blocked")
    finally:
        sys.path.pop(0)

    # Read paused 2D fight labels only; do not change any Hollow Knight systems.
    for path in sorted((root / "data/arenas").glob("hollow_knight_*.json")):
        d = pools.read(path)
        append(d["id"], d["name"], "Hollow Knight", "Paused 2D fight", [],
               "Separate 2D arena runtime; ordinary 3D field/POI placement is unavailable.",
               status="Paused; separate 2D runtime")

    rows.sort(key=lambda r: (r["game"].casefold(), r["name"].casefold(), r["type"], r["key"]))
    # Every catalog boss remains traceable, including aliases/helpers omitted above.
    by_model = defaultdict(set)
    for id_, keys in list(related.items()):
        if id_ in defs and defs[id_].get("native_assets"):
            by_model[defs[id_].get("spawn", {}).get("model")].update(keys)
    for id_, d in defs.items():
        if id_.startswith(("native.c", "nr.")):
            related[id_].update(by_model[d.get("spawn", {}).get("model", d.get("model"))])
    references = []
    for id_, d in sorted(defs.items()):
        if d.get("kind") not in ("boss", "miniboss"):
            continue
        if not related[id_] and d.get("equivalent_to"):
            related[id_].update(related[d["equivalent_to"]])
        references.append([id_, name(d), game(d), d.get("kind"), d.get("status"),
                           d.get("encounter_role", ""), "; ".join(sorted(parents[id_])),
                           d.get("equivalent_to", ""), "; ".join(sorted(related[id_])),
                           d.get("universal_exclude_reason", "")])
    authored = pools.read(root / "data/poopreign/custom_nightlords.json")["entries"]
    authored = [d for d in authored if not any(x.startswith("hd2.") for x in
                re.findall(r'"(?:id|planned_registry)"\s*:\s*"([^"]+)"', json.dumps(d)))]
    return rows, references, authored


def choice(value):
    if value is None or str(value).strip().casefold() in ("", "pending"):
        return ""
    normalized = str(value).strip().casefold().replace(" ", "_")
    if normalized not in CHOICES:
        raise ValueError(f"Encounter type must be Nightboss, Field boss, POI boss, or blank, got {value!r}")
    return normalized


def load_choices(path, rows):
    from openpyxl import load_workbook
    wb = load_workbook(path, data_only=False, read_only=True)
    try:
        ws = wb["Bosses"]
        headers = next(ws.iter_rows(values_only=True))
        positions = {v: i for i, v in enumerate(headers)}
        legacy = "Encounter type" not in positions and "Field boss?" in positions
        required = ["Review ID", "Field boss?" if legacy else "Encounter type",
                    "Your notes" if legacy else "Encounter notes"]
        if any(h not in positions for h in required):
            raise ValueError("Missing Bosses columns: " + ", ".join(required))
        known, seen, selections = {r["key"] for r in rows}, set(), {}
        for cells in ws.iter_rows(min_row=2, values_only=True):
            id_, value, note = [cells[positions[h]] for h in required]
            if not id_:
                if any(v is not None for v in cells):
                    raise ValueError("A nonempty review row has no Review ID")
                continue
            if id_ not in known or id_ in seen:
                raise ValueError(f"Unknown or repeated Review ID: {id_}")
            seen.add(id_)
            if note is not None and not isinstance(note, str):
                raise ValueError(f"Your notes must be text: {id_}")
            if legacy:
                previous = "" if value is None else str(value).strip().casefold()
                if previous not in ("", "pending", "yes", "no"):
                    raise ValueError(f"Invalid legacy field-boss choice: {value!r}")
                value = "field_boss" if previous == "yes" else ""
                if previous == "no":
                    note = "\n".join(x for x in [note, "Earlier choice: exclude from field bosses."] if x)
            else:
                value = choice(value)
            if value or note:
                selections[id_] = {"choice": value, "notes": note or ""}
        if seen != known:
            raise ValueError("Catalog changed or rows removed; missing " + str(len(known - seen)) +
                             " review rows. Reconcile the workbook before importing.")
        return selections
    finally:
        wb.close()


def resolve_choices(rows, selections, complete=False, role_overrides=None):
    """Resolve planning roles; origin is independent of the merged game group.

    A role never changes import readiness or splits phases into independent actors.
    The completed-review defaults apply to this reviewed snapshot, not future imports.
    """
    result = {}
    for row in rows:
        selected = selections.get(row["key"], {})
        primary, notes = selected.get("choice", ""), selected.get("notes", "")
        native = row["type"] in ("Native encounter", "Native body only", "Vanilla Nightlord identity")
        roles = []
        if primary:
            roles = [primary] if primary != "nightboss" else []
            if re.search(r"\bnightlord\b", notes, re.I):
                roles.append("nightlord")
            roles.extend("night" + n for n in re.findall(r"\bnight\s*([12])\b", notes, re.I))
            if primary == "nightboss" and not roles:
                roles.append("nightboss")
            if re.search(r"\bfield(?:\s+boss)?\b", notes, re.I):
                roles.append("field_boss")
            if re.search(r"\bpoi(?:\s+boss)?\b", notes, re.I):
                roles.append("poi_boss")
            if native and re.search(r"\balready\b.*\bnightboss\b", notes, re.I):
                roles.append("preserve_vanilla")
            basis = "owner_selection_and_encounter_notes"
        elif complete:
            roles = ["preserve_vanilla" if native else "enemy"]
            basis = "owner_blank_vanilla_rule" if native else "owner_blank_import_rule"
        else:
            basis = "awaiting_owner_review"
        result[row["key"]] = dict(
            name=row["name"], game=row["game"],
            provenance="vanilla_nightreign" if native else "import",
            selected_type=primary, roles=list(dict.fromkeys(roles)), basis=basis,
            notes=notes, source_registry_ids=row["roots"] or row["members"],
            readiness=row["status"], preserves_content_holds=True,
            preserve_existing_placement=bool(not primary and native and complete))
        if primary == "nightboss" and re.search(r"\bnightreign\b.*\bversion\b", notes, re.I):
            result[row["key"]]["source_preference"] = "vanilla_nightreign_version"

    # Explicit owner requests from the completed workbook. Keep the raw notes too.
    artorias = result.get("ds1.artorias", {})
    if artorias.get("source_preference"):
        target = next((r for r in rows if r["type"] == "Native encounter" and r["name"] == "Knight Artorias"), None)
        if target:
            artorias["selection_alias_of"] = target["key"]
            artorias["source_registry_ids"] = target["roots"]
            artorias["readiness"] = target["status"]
            artorias["original_import_readiness"] = next(r["status"] for r in rows if r["key"] == "ds1.artorias")
    nameless = result.get("native.c7900.boss", {})
    if nameless.get("source_preference"):
        target = next((r for r in rows if r["type"] == "Native encounter" and
                       r["name"] == "King of the Storm (Nameless King)"), None)
        if target and result[target["key"]]["selected_type"]:
            nameless["selection_alias_of"] = target["key"]
            nameless["source_registry_ids"] = target["roots"]
            result[target["key"]]["required_phase_registry_ids"] = ["native.c7900.boss"]
            result[target["key"]]["phase_integration_status"] = "requires_verification_not_certified_by_role_choice"
    for key, override in (role_overrides or {}).items():
        if key not in result:
            raise ValueError("Unknown owner role correction: " + key)
        result[key].update(override)
        result[key]["basis"] = "owner_explicit_role_correction"
        result[key]["preserves_content_holds"] = True
    return result


def write_review_results(rows, selections, resolved, path=ROOT / "docs/ENCOUNTER_REVIEW_RESULTS.md"):
    counts = Counter(s["choice"] for s in selections.values() if s.get("choice"))
    defaults = Counter(r["roles"][0] for r in resolved.values() if not r["selected_type"])
    lines = ["# Accepted encounter review", "",
             f"Owner review completed: {len(rows)} entries. Explicit selections: "
             f"{counts['nightboss']} Nightboss, {counts['field_boss']} Field boss, {counts['poi_boss']} POI boss.", "",
             f"Blank entries: {defaults['enemy']} imports become enemies; "
             f"{defaults['preserve_vanilla']} vanilla entries retain their existing role and placement.", "",
             "Source provenance determines the blank rule. Elden Ring imports remain imports even though Elden Ring and Nightreign share a game group.",
             "These are accepted planning roles. Partial, planned, shelved and paused content retains its holds. Phases/helpers remain dependencies.",
             "Explicit later owner corrections are recorded in the completed workbook; unrelated choices and notes are preserved. Runtime pools and installed assets have not been migrated.", "",
             "## Notes that affect encounter construction", "",
             "- Artorias: use the native Nightreign DLC version. The imported Artorias selection redirects to Knight Artorias; do not add a second encounter vote. The two rows represented imported and native versions.",
             "- Nameless King: King of the Storm and Nameless King are bodies/phases of the same native fight; do not turn the two selected rows into two independent encounters. Phase fidelity still needs verification.",
             "- Ornstein and Smough: one Night 1 duo, with both original rows and notes retained.",
             "- Capra Demon: include two dogs. Do not substitute unrelated creatures if the required source dogs are unavailable.",
             "- Ruin Sentinels: all three in the Night 1 encounter; retain the companion contract.",
             "- Looking Glass Knight: Night 1 with shield summons. The source game is Dark Souls II; the owner's exact note is retained.",
             "- Duke's Dear Freja: add the field-boss role while preserving its existing native Night encounter.",
             "- The Pursuer: both field and POI boss. Darkeater Midir: both field and Night 2.",
             "- Rathalos, Nergigante and Vaal Hazak: both Night 1 and field boss.",
             "- Granny: both Nightboss and POI boss, with greatly reduced HP in the POI variant. The owner did not specify a numeric HP multiplier.", "",
             "- Later explicit owner corrections: Putrescent Knight, Commander Gaius and God-Devouring Serpent are field bosses. Serpent's imported body redirects to its already-selected complete field encounter. Margit stays the existing vanilla Night 1 fight; the imported row does not add a duplicate.", "",
             "## Resolved entries", "",
             "| Game | Boss / fight | Resolved roles | Origin | Encounter notes |",
             "| --- | --- | --- | --- | --- |"]

    def cell(value):
        return str(value).replace("|", "\\|").replace("\r", "").replace("\n", "<br>")

    for row in rows:
        entry = resolved[row["key"]]
        roles = ", ".join(ROLE_LABELS[r] for r in entry["roles"])
        if entry.get("selection_alias_of"):
            roles += " (shared selection: " + resolved[entry["selection_alias_of"]]["name"] + ")"
        lines.append("| " + " | ".join(cell(v) for v in [row["game"], row["name"], roles,
                                                          entry["provenance"], entry["notes"]]) + " |")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def write_checklist(rows, selections, path=CHECKLIST, resolved=None):
    lines = ["# Boss encounter review", "",
             "Choose Nightboss, Field boss, or POI boss in the workbook's Bosses tab and add Encounter notes.",
             ("Review complete: unfilled imports become enemies; unfilled vanilla entries keep their existing role and placement."
              if resolved else "Blank means undecided. Nightboss leaves the exact night unassigned; specify Night 1, Night 2, or Nightlord in notes if desired."),
             "Elden Ring, its DLC, and Nightreign share one game group. HD2 is excluded. Ratings are hidden.",
             "Phases/helpers are in the workbook reference tab. Native stat variants share a row; distinct group fights remain separate.",
             "Planned, partial, paused and body-only entries are visible, with their limitations. A selection never enables an import.",
             "Existing authored encounters are listed separately in the workbook; their assignments are preserved.", ""]
    current = None
    for row in rows:
        if row["game"] != current:
            current = row["game"]
            lines.extend(["", "## " + current, ""])
        selected = selections.get(row["key"], {})
        mark = "x" if selected.get("choice") else " "
        label = row["name"]
        suffix = "" if row["status"].startswith("Registered;") else " — " + row["status"]
        if selected.get("choice"):
            suffix += " — " + CHOICES[selected["choice"]]
        if resolved:
            suffix += " — Resolved: " + ", ".join(ROLE_LABELS[r] for r in resolved[row["key"]]["roles"])
        lines.append(f"- [{mark}] **{label}**{suffix} (`{row['key']}`)")
        other_names = [n for n in row["includes"].split("; ") if n and n != label]
        if other_names and row["type"].startswith("Imported"):
            lines.append("  Includes phases/helpers: " + "; ".join(other_names))
        if selected.get("notes"):
            lines.append("  Owner note: " + selected["notes"].replace("\n", " "))
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def export(rows, references, authored, selections, path):
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.worksheet.datavalidation import DataValidation
    from openpyxl.worksheet.table import Table, TableStyleInfo
    wb = Workbook()
    wb.remove(wb.active)
    completed = pools.read(POLICY)["review"].get("choices_complete", False)

    def sheet(title, headers, values):
        ws = wb.create_sheet(title)
        ws.append(headers)
        for row in values:
            ws.append(row)
        ws.freeze_panes = "D2" if title == "Bosses" else "A2"
        ws.sheet_view.showGridLines = False
        for cell in ws[1]:
            cell.fill = PatternFill("solid", fgColor="243B53")
            cell.font = Font(color="FFFFFF", bold=True)
        for column in ws.columns:
            key = column[0].value
            width = 75 if key in ("Notes", "Guidance", "Description", "Reason", "Details") else 48 if key in (
                "Boss / fight", "Review ID", "Registry ID", "Review rows", "Source registry IDs") else 25
            ws.column_dimensions[column[0].column_letter].width = width
        for cells in ws.iter_rows(min_row=2):
            for cell in cells:
                cell.alignment = Alignment(vertical="top", wrap_text=True)
                if isinstance(cell.value, str):
                    cell.data_type = "s"
        if ws.max_row > 1:
            table = Table(displayName=title.replace(" ", "") + "Table", ref=ws.dimensions)
            table.tableStyleInfo = TableStyleInfo(name="TableStyleMedium2", showRowStripes=True)
            ws.add_table(table)
        return ws

    sheet("Start here", ["Topic", "Guidance"], [
        ["Your task", "Choose Nightboss, Field boss, or POI boss in Encounter type. Describe the encounter in Encounter notes."
         + (" Completed review: blank imports become enemies; blank vanilla entries stay unchanged." if completed else " Leave undecided entries blank.")],
        ["Choices", ("Completed review: blank imports become enemies; blank vanilla entries retain their existing role and placement. " if completed else "Blank means undecided. ")
         + "Nightboss leaves the exact night unassigned unless notes specify Night 1, Night 2, or Nightlord. Notes may request additional roles."],
        ["Encounter notes", "Add enemy types, boss counts, waves, phases, timing, area themes, companions, or other encounter details. Notes are free text and remain attached to the selected boss."],
        ["Five boss groups", "Night 1 (enemies then boss); Night 2 (enemies then boss); Nightlord; Field boss; POI boss with its matching enemy group."],
        ["Game groups", "Elden Ring, Shadow of the Erdtree and Nightreign are ONE game group. Distinct imported/native boss versions stay distinguishable. Native Souls crossover bosses retain their original games."],
        ["Enemy placement", "Keep existing spawn locations. Assign coherent groups by game, then original area/biome. Pair POI bosses with those area's enemies. No equal-size or equal-variety requirement; one-type groups are allowed."],
        ["Difficulty", "Owner encounter choices take priority over ratings. Ignore ratings for enemy grouping. After these choices, existing ratings may loosely guide unassigned bosses. Ratings will be redesigned later; stat scaling is separate."],
        ["Scope", "MHW included, including unregistered roster entries. HD2 excluded entirely for its future system. Hollow Knight stays paused in its separate 2D runtime."],
        ["Duplicates", "Later phases and helpers live in Actor reference. Repeated native stat variants of the same named composition share a choice; separate multi-boss compositions keep separate rows. A parent choice includes its actual phases/helpers."],
        ["Readiness", "Registered is not a gameplay certification. Planned, partial, body-only and paused entries are marked. No choice removes technical holds or makes unavailable content playable."],
        ["Authored encounters", "Authored fights lists existing designs and their existing placement. Those placements are preserved, not new assignments. Individual boss choices do not rewrite authored recipes."],
        ["Save choices", "Save this workbook, then tell Codex. Import saves only planning choices to encounter_rework.json. No build, installation, game launch, or runtime pool edits."],
        ["Refresh", "Export refuses to overwrite a workbook unless --refresh is given. Refresh validates and preserves all existing choices and notes. If the catalog changed, reconcile it before refreshing."],
    ])
    ws = sheet("Bosses", ["Game", "Boss / fight", "Encounter type", "Encounter notes", "Entry type",
                            "Readiness", "Review ID", "Source registry IDs", "Registry status", "Notes",
                            "Includes phases / helpers"],
               [[r["game"], r["name"], CHOICES.get(selections.get(r["key"], {}).get("choice", ""), ""),
                 selections.get(r["key"], {}).get("notes", ""), r["type"], r["status"], r["key"],
                 "; ".join(r["roots"] or r["members"]), r["registry_status"], r["notes"], r["includes"]] for r in rows])
    validation = DataValidation(type="list", formula1='"Nightboss,Field boss,POI boss"', allow_blank=True)
    validation.errorTitle = "Choose an encounter type"
    validation.error = "Choose Nightboss, Field boss, POI boss, or leave undecided rows blank."
    validation.showErrorMessage = True
    validation.errorStyle = "stop"
    ws.add_data_validation(validation)
    validation.add(f"C2:C{ws.max_row}")
    for cells in ws.iter_rows(min_row=2, min_col=3, max_col=4):
        for cell in cells:
            cell.fill = PatternFill("solid", fgColor="FFF2CC")
    ws.column_dimensions["B"].width = 60
    ws.column_dimensions["C"].width = 22
    ws.column_dimensions["D"].width = 75
    ws.column_dimensions["H"].hidden = True
    ws.column_dimensions["I"].hidden = True
    ws.column_dimensions["K"].width = 65
    sheet("Authored fights", ["Boss / fight", "Existing placement", "Status", "Review ID", "Description"],
          [[d["name"], d.get("placement", "custom_nightlord"), d.get("status", ""), d["id"], d.get("description", "")]
           for d in sorted(authored, key=lambda d: d["name"].casefold())])
    sheet("Actor reference", ["Registry ID", "Boss / fight", "Game", "Kind", "Registry status", "Actor role",
                              "Parent actors", "Alias of", "Review rows", "Reason"], references)
    counts = Counter(r["game"] for r in rows)
    summary = sheet("Game summary", ["Game", "Review entries", *CHOICES.values(),
                                      "Unfilled (default applies)" if completed else "Undecided"],
          [[g, n, *[sum(selections.get(r["key"], {}).get("choice") == kind for r in rows if r["game"] == g)
                    for kind in CHOICES],
            sum(not selections.get(r["key"], {}).get("choice") for r in rows if r["game"] == g)]
           for g, n in sorted(counts.items())])
    # Trusted formulas make progress counts update as the owner edits the sheet.
    for i in range(2, summary.max_row + 1):
        for column, label in enumerate(CHOICES.values(), start=3):
            summary.cell(i, column, f'=COUNTIFS(Bosses!$A$2:$A${ws.max_row},A{i},Bosses!$C$2:$C${ws.max_row},"{label}")')
        summary.cell(i, 6, f'=B{i}-SUM(C{i}:E{i})')
    wb.active = 1
    path.parent.mkdir(parents=True, exist_ok=True)
    wb.save(path)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("export", "import"))
    parser.add_argument("--workbook", type=Path, default=WORKBOOK)
    parser.add_argument("--refresh", action="store_true", help="Preserve and validate edits before refreshing an existing workbook")
    parser.add_argument("--complete", action="store_true", help="Record the owner's explicit completion and apply blank-row rules")
    args = parser.parse_args()
    if args.complete and args.command != "import":
        parser.error("--complete applies only to import, after the owner finishes review")
    rows, references, authored = build_inventory()
    policy = pools.read(POLICY)
    selections = policy["review"]["boss_choices"]
    if args.command == "import":
        selections = load_choices(args.workbook, rows)
        policy["review"]["boss_choices"] = selections
        if args.complete:
            policy["review"]["choices_complete"] = True
        if policy["review"].get("choices_complete"):
            if policy.get("poi_group_design", {}).get("theme_pool_count"):
                policy["status"] = "consolidated_theme_pools_ready_for_owner_review"
                policy["enemy_placement"]["assignment_status"] = "consolidated_theme_pools_ready_for_owner_boss_or_encampment_choices"
            else:
                policy["status"] = "owner_review_complete_ready_for_area_grouping"
                policy["enemy_placement"]["assignment_status"] = "owner_review_complete_ready_for_source_area_grouping"
            policy["review"]["blank_means"] = "import_enemy_or_preserve_vanilla_by_provenance"
            policy["review"]["blank_import_role"] = "enemy"
            policy["review"]["blank_vanilla_rule"] = "preserve_existing_role_and_placement"
            policy["review"]["defaults_scope"] = "completed_review_snapshot_future_imports_require_review"
            policy["review"]["source_workbook_sha256"] = hashlib.sha256(args.workbook.read_bytes()).hexdigest()
            policy["review"]["resolved_choices"] = resolve_choices(rows, selections, complete=True,
                role_overrides=policy["review"].get("role_overrides", {}))
            write_review_results(rows, selections, policy["review"]["resolved_choices"])
        POLICY.write_text(json.dumps(policy, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    else:
        if args.workbook.exists():
            if not args.refresh:
                parser.error("Workbook already exists; use --refresh to preserve its choices and notes.")
            selections = load_choices(args.workbook, rows)
        export(rows, references, authored, selections, args.workbook)
    completed = policy["review"].get("choices_complete", False)
    write_checklist(rows, selections, resolved=resolve_choices(rows, selections, complete=True,
        role_overrides=policy["review"].get("role_overrides", {})) if completed else None)
    print(f"{len(rows)} review rows, {len(references)} actor references, {len(authored)} existing authored fights.")
    print(f"Workbook: {args.workbook}\nChecklist: {CHECKLIST}")
    print("Planning only. No runtime pools, ratings, stats, assets or installed files changed.")


if __name__ == "__main__":
    main()
