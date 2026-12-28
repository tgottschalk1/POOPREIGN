"""Export/import the owner's separate final Nightlord workbook. No game/tests/install."""
import argparse
from copy import deepcopy
import json
import math
import re
from pathlib import Path

import difficulty
import difficulty_workbook
import nightlord_designs as nd
import universal_pools

DESIGN_FIELDS = ["id", "name", "difficulty", "weight", "status", "arena", "description", "special_rules", "notes", "placement"]
STAGE_FIELDS = ["design_id", "stage_index", "stage_name", "trigger", "of", "fraction", "delay_s", "actor_id", "count", "required", "offset_x", "offset_z", "notes", "actor_kind", "actor_name", "stage_rules_json", "actor_rules_json"]
STAGE_EDITABLE = {"name", "trigger", "of", "fraction", "delay_s", "notes", "actors"}
ACTOR_EDITABLE = {"id", "missing", "unspecified", "roster", "count", "required", "offset"}


def json_object(value):
    result = json.loads(value) if value else {}
    if not isinstance(result, dict):
        raise ValueError("Rule/archive JSON must be an object")
    return result


def write(path, data):
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf8")


def export(path):
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.worksheet.datavalidation import DataValidation
    from openpyxl.worksheet.table import Table, TableStyleInfo
    wb = Workbook()
    wb.remove(wb.active)

    def sheet(name, headers, rows, blank=False):
        ws = wb.create_sheet(name)
        ws.append(headers)
        for row in rows:
            ws.append(row)
        if blank and ws.max_row == 1:
            ws.append([None] * len(headers))
        ws.freeze_panes = "C2"
        ws.sheet_view.showGridLines = False
        for cell in ws[1]:
            cell.font = Font(bold=True, color="FFFFFF")
            cell.fill = PatternFill("solid", fgColor="502A64")
        for col in ws.columns:
            ws.column_dimensions[col[0].column_letter].width = 62 if col[0].value in ("value", "description", "special_rules", "notes", "integration_note") else 40 if col[0].value in ("id", "actor_id", "design_id", "name") else 22
        for row in ws.iter_rows(min_row=2):
            for cell in row:
                cell.alignment = Alignment(vertical="top", wrap_text=True)
                if isinstance(cell.value, str) and cell.value.startswith(("=", "+", "-", "@")):
                    cell.data_type = "s"
        if ws.max_row > 1:
            table = Table(displayName="NL" + name.replace(" ", ""), ref=ws.dimensions)
            table.tableStyleInfo = TableStyleInfo(name="TableStyleMedium4", showRowStripes=True)
            ws.add_table(table)
        return ws

    doc = difficulty.read(nd.DESIGNS)
    designs = doc.get("entries", [])
    sheet("Read Me", ["topic", "value"], [
        ("Purpose", "Owner-authored encounters. placement chooses custom_nightlord (final/day 3), night1, night2 or poi. Demoted fights stay here for authoring but cannot enter the final pool."),
        ("Current status", f"{len(designs)} saved owner designs. Native final-arena adapter implemented with offline checks. Installation and gameplay verification remain pending; missing actors/counts are separate holds."),
        ("Nightlord Designs", "One row per whole custom fight. Fill name, difficulty (1-10), description and rules. Stable IDs start custom.nightlord. . Weight defaults to 1; status defaults to DRAFT."),
        ("Stages", "One row per actor in a stage; repeat the design_id and stage_index for simultaneous actors. Stage numbers start at 1. Trigger: start, previous_cleared, health_below or delay."),
        ("Actor IDs", "Copy an id from Actor Reference. Use a fight's first phase; registry successors/companions remain dependencies. Pending adapters and reference-only identities are clearly marked."),
        ("Difficulty", "Every saved fight gets a numeric difficulty. If a DRAFT has no score yet, import gives it the provisional target 9.5. APPROVED requires your explicit difficulty. The number is not combat certification."),
        ("Special rules", "Describe any mechanics you want in plain language. These notes require implementation; they are not automatically executable."),
        ("Preserved rules", "Stages retains branching, repeat/intermission and other advanced rules in stage_rules_json / actor_rules_json. actor_kind is registry, missing, unspecified or roster; unresolved names/counts stay unresolved. Do not replace them with arbitrary actors."),
        ("Source Archive", "Original approved/selected workbook rows and exact structured recipes are preserved for reference. Original 11/12 scores are retained here; transferred scores cap at 10 for the shared scale."),
        ("Status", "DRAFT = idea; APPROVED = owner design approval; SHELVED = retain but don't select. Approval never declares an adapter installed or gameplay verified."),
        ("Pool separation", "Only custom.nightlord.* designs can enter custom_nightlord. Vanilla Nightlords belong to the general boss roster. An empty custom pool has no vanilla fallback."),
        ("Vanilla Nightlords", "See Vanilla Boss Transfers. Complete fights are planned general-boss entries, still blocked until their full phase/arena adapters exist."),
        ("Health bars", "Simultaneous bosses, overlapping joins and death branches share one bar. Each cleared gauntlet stage, repeated wave and intermission gets its own fresh bar. Future round health/names and phase counts remain hidden."),
        ("Activation", "Keep nightlord.custom_pool.enabled false until a complete custom native package is compiled and installed. A config switch alone cannot activate it. The launcher checks the installed arena/menu/completion receipt and file hashes."),
        ("Import", "tools/.venv/Scripts/python.exe tools/poopreign/nightlord_workbook.py import --workbook docs/Nightreign_Custom_Nightlords.xlsx"),
        ("Refresh", "tools/.venv/Scripts/python.exe tools/poopreign/nightlord_workbook.py export"),
        ("Original workbook", "The v8 workbook is historical source material. Transferred approved/selected ideas now belong to custom final Nightlords; source IDs are reserved against ordinary-pool selection.")])
    ws = sheet("Nightlord Designs", DESIGN_FIELDS, [[d.get(k, "") for k in DESIGN_FIELDS] for d in designs], blank=True)
    for column, kind, a, b in (("C", "decimal", "1", "10"), ("D", "decimal", "0.001", "1000"), ("E", "list", '"DRAFT,APPROVED,SHELVED"', None), ("J", "list", '"custom_nightlord,night1,night2,poi"', None)):
        dv = DataValidation(type=kind, formula1=a, formula2=b, operator="between" if kind == "decimal" else None, allow_blank=True)
        dv.showErrorMessage = True
        ws.add_data_validation(dv)
        dv.add(f"{column}2:{column}1048576")
    stages = []
    for d in designs:
        for index, stage in enumerate(d.get("stages", []), 1):
            for actor in stage.get("actors", []):
                kind = next((k for k in ("missing", "unspecified", "roster") if k in actor), "registry")
                rules = {k: v for k, v in stage.items() if k not in STAGE_EDITABLE}
                actor_rules = {k: v for k, v in actor.items() if k not in ACTOR_EDITABLE}
                stages.append([d["id"], index, stage.get("name", ""), stage.get("trigger", "start" if index == 1 else "previous_cleared"),
                               stage.get("of", ""), stage.get("fraction", ""), stage.get("delay_s", ""), actor.get("id", ""), actor.get("count", 1 if kind == "registry" else None), actor.get("required", True),
                               *actor.get("offset", [0, 0]), stage.get("notes", ""), kind, actor.get(kind, "") if kind != "registry" else "",
                               json.dumps(rules, ensure_ascii=False) if rules else "", json.dumps(actor_rules, ensure_ascii=False) if actor_rules else ""])
    sheet("Stages", STAGE_FIELDS, stages, blank=True)
    sheet("Source Archive", ["design_id", "original_workbook", "original_sheet", "original_row", "original_rating", "original_status", "original_composition", "source_json"],
          [[d["id"], s.get("workbook", ""), s.get("sheet", ""), s.get("row", ""), s.get("difficulty", ""), s.get("status", ""), s.get("composition", ""), json.dumps(s, ensure_ascii=False)]
           for d in designs if (s := d.get("source"))])
    ratings = difficulty.read(difficulty.RATINGS)["entries"]
    actors = []
    for id_, d in sorted(universal_pools.definitions().items()):
        p = d.get("spawn_difficulty", ratings.get(id_, {}))
        if d.get("kind") not in ("boss", "miniboss", "enemy"):
            continue
        note = p.get("integration_note") or d.get("universal_exclude_reason", "")
        actors.append([id_, d.get("display_name", id_), p.get("rating"), d.get("kind"), d.get("status"), bool(d.get("spawnable")), bool(p.get("integration_hold")), note])
    sheet("Actor Reference", ["id", "name", "rating", "registry_kind", "status", "spawnable", "integration_hold", "integration_note"], actors)
    vanilla = difficulty.read(nd.VANILLA_BOSSES)["entries"] if nd.VANILLA_BOSSES.exists() else []
    sheet("Vanilla Boss Transfers", ["id", "name", "rating", "intended_pool", "integration_status", "integration_note"],
          [[d["id"], d["display_name"], ratings.get(d["id"], {}).get("rating"), "general boss", d["integration_status"], d["integration_reason"]] for d in vanilla])
    pending = nd.pool_document(doc, universal_pools.definitions())["pending"]
    sheet("Design Readiness", ["id", "name", "difficulty", "pool", "status", "enabled", "reason"],
          [[d[k] for k in ("id", "name", "difficulty", "pool", "status", "enabled", "reason")] for d in pending])
    wb.save(path)
    print(f"Wrote {path}; {len(designs)} owner designs, no test or installation.")


def import_workbook(path):
    from openpyxl import load_workbook
    wb = load_workbook(path, read_only=True, data_only=False)

    def rows(name):
        values = wb[name].iter_rows(values_only=True)
        headers = next(values)
        for row in values:
            if any(v is not None for v in row):
                yield dict(zip(headers, row))

    doc = difficulty.read(nd.DESIGNS)
    previous = {d["id"]: d for d in doc.get("entries", [])}
    result = {}
    for row in rows("Nightlord Designs"):
        if not row.get("name") and not row.get("id"):
            continue
        id_ = row.get("id") or nd.PREFIX + re.sub(r"[^a-z0-9]+", "_", row["name"].lower()).strip("_")
        if id_ in result:
            raise ValueError("Duplicate Nightlord design: " + id_)
        status = str(row.get("status") or "DRAFT").upper()
        rating = row.get("difficulty")
        if rating is None and status != "APPROVED":
            rating = doc["policy"]["default_target_rating"]
        result[id_] = deepcopy(previous.get(id_, {}))
        result[id_].update({k: row.get(k) or "" for k in ("name", "arena", "description", "special_rules", "notes")})
        result[id_].update(id=id_, difficulty=rating, weight=row.get("weight") if row.get("weight") is not None else 1,
                           placement=row.get("placement") or previous.get(id_,{}).get("placement","custom_nightlord"),
                           status=status, stages=[], rating_basis=previous.get(id_, {}).get("rating_basis", "owner_authored") if rating == previous.get(id_, {}).get("difficulty") else "owner_authored" if row.get("difficulty") is not None else "provisional_draft_target")
    if "Source Archive" in wb.sheetnames:
        for row in rows("Source Archive"):
            if row.get("design_id") in result and row.get("source_json"):
                result[row["design_id"]]["source"] = json_object(row["source_json"])
    grouped = {}
    for row in rows("Stages"):
        id_, index = row.get("design_id"), row.get("stage_index")
        if id_ not in result:
            raise ValueError("Stage names an unknown design: " + str(id_))
        if isinstance(index, bool) or not isinstance(index, (int, float)) or not math.isfinite(index) or index < 1 or int(index) != index:
            raise ValueError("Stage index must be a positive integer: " + str(id_))
        kind = row.get("actor_kind") or "registry"
        if kind not in ("registry", "missing", "unspecified", "roster"):
            raise ValueError("Unknown actor_kind: " + str(kind))
        actor = row.get("actor_id") if kind == "registry" else row.get("actor_name")
        if not actor:
            raise ValueError("Stage needs an actor_id or unresolved actor_name: " + str(id_))
        trigger = row.get("trigger") or ("start" if index == 1 else "previous_cleared")
        if trigger not in ("start", "previous_cleared", "health_below", "delay"):
            raise ValueError("Unsupported stage trigger: " + str(trigger))
        extra_rules = json_object(row.get("stage_rules_json"))
        if STAGE_EDITABLE.intersection(extra_rules):
            raise ValueError("Stage rules JSON cannot override editable stage columns")
        stage = dict(extra_rules, name=row.get("stage_name") or "", trigger=trigger, of=row.get("of") or "",
                     fraction=row.get("fraction") if row.get("fraction") is not None else .5,
                     delay_s=row.get("delay_s") if row.get("delay_s") is not None else 0,
                     notes=row.get("notes") or "")
        for key in ("fraction", "delay_s"):
            if not isinstance(stage[key], (int, float)) or not math.isfinite(stage[key]):
                raise ValueError("Invalid stage " + key)
        if not 0 < stage["fraction"] <= 1 or stage["delay_s"] < 0:
            raise ValueError("Stage fraction must be 0..1 and delay nonnegative")
        key = id_, int(index)
        if key in grouped and stage != {k: v for k, v in grouped[key].items() if k != "actors"}:
            raise ValueError("Conflicting settings for actors in stage: " + str(key))
        grouped.setdefault(key, {**stage, "actors": []})
        count = row.get("count") if row.get("count") is not None else (1 if kind == "registry" else None)
        if count is not None and (isinstance(count, bool) or not isinstance(count, (int, float)) or not math.isfinite(count) or count < 1 or int(count) != count):
            raise ValueError("Actor count must be a positive integer")
        offsets = [row.get(k) if row.get(k) is not None else 0 for k in ("offset_x", "offset_z")]
        if any(not isinstance(v, (int, float)) or not math.isfinite(v) for v in offsets):
            raise ValueError("Offsets must be finite numbers")
        required = row.get("required")
        if required is None:
            required = True
        if isinstance(required, str):
            if required.lower() not in ("true", "false", "yes", "no"):
                raise ValueError("required must be TRUE or FALSE")
            required = required.lower() in ("true", "yes")
        if not isinstance(required, bool):
            raise ValueError("required must be TRUE or FALSE")
        actor_rules = json_object(row.get("actor_rules_json"))
        if ACTOR_EDITABLE.intersection(actor_rules):
            raise ValueError("Actor rules JSON cannot override editable actor columns")
        actor_rules.update({"id" if kind == "registry" else kind: actor, "count": int(count) if count is not None else None,
                            "required": required, "offset": offsets})
        grouped[key]["actors"].append(actor_rules)
    for id_, d in result.items():
        indices = sorted(i for design, i in grouped if design == id_)
        if indices and indices != list(range(1, len(indices) + 1)):
            raise ValueError("Stage numbers must be consecutive starting at 1: " + id_)
        d["stages"] = [grouped[id_, i] for i in indices]
    doc["entries"] = list(result.values())
    pool = nd.pool_document(doc, universal_pools.definitions())
    wb.close()
    write(nd.DESIGNS, doc)
    write(nd.POOL, pool)
    print(f"Saved {len(result)} custom designs, all disabled pending the final Nightlord adapter. No tests/build/install.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("export", "import"))
    parser.add_argument("--workbook", type=Path, default=nd.WORKBOOK)
    args = parser.parse_args()
    if args.command == "export":
        export(args.workbook)
    else:
        import_workbook(args.workbook)
