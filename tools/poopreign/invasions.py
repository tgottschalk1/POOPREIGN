"""Editable invasion workbook and runtime compiler. No regulation/map/DLL builds.

export creates the workbook; import preserves its designs; apply imports and
validates everything before atomically replacing the runtime definitions.
Existing workbooks are never replaced without --refresh (which first imports
their edits and saves a backup). Draft ideas may contain unresolved enemies.
"""
import argparse
from collections import Counter
from copy import deepcopy
from datetime import datetime, timezone
import hashlib
import json
import math
import os
from pathlib import Path
import re
import shutil

import universal_pools

ROOT = universal_pools.ROOT
DESIGNS = ROOT / "data/poopreign/invasions.json"
RUNTIME = ROOT / "data/poopreign/invasions_runtime.json"
WORKBOOK = ROOT / "docs/Nightreign_Invasions.xlsx"
AVAILABLE = {"PLAYABLE", "EXISTING", "IMPLEMENTED_PENDING_USER_TEST", "COMPLETE"}
HEADERS = ["Short ID", "Name", "Status", "Enabled", "Weight", "Days", "First loop", "Last loop",
           "Max per expedition", "Repeat cooldown (min)", "Spawn distance (m)", "Time limit (min)",
           "Description", "Mechanics notes", "Reward notes", "Notes"]
WAVE_HEADERS = ["Invasion ID", "Wave", "Delay after previous wave (s)", "Enemy", "Count", "Notes", "Wave notes"]
SCHEDULE_HEADERS = ["Minimum loop", "Day", "Check interval min (min)", "Check interval max (min)", "Chance (%)"]
SETTINGS = {
    "enabled": (True, "Allow READY and enabled invasions. All shipped examples are disabled drafts."),
    "first_check_s": (180, "Minimum gameplay seconds before the first check; the schedule may wait longer."),
    "global_cooldown_s": (120, "Minimum gameplay seconds after an invasion finishes or fails."),
    "failed_check_bonus": (0.05, "Chance added after a failed roll: 0.05 means five percentage points; 0 disables."),
    "max_check_chance": (0.65, "Cap for chance per check, as a fraction from 0 to 1."),
    "max_events_per_expedition": (3, "Limit across Day 1 and Day 2 of one expedition."),
    "max_events_per_day": (2, "Maximum invasion starts during one day."),
    "max_active_actors": (24, "Conservative maximum source-family bodies in one invasion wave."),
}


def write(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(value, indent=2, ensure_ascii=False, allow_nan=False) + "\n", encoding="utf-8")
    os.replace(temporary, path)


def stamp():
    return datetime.now().strftime("%Y%m%d-%H%M%S-%f")


def backup(path):
    path = Path(path)
    if path.exists():
        dest = ROOT / "backups/invasions" / stamp() / path.name
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(path, dest)


def number(value, field, low, high, integer=False):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise ValueError(f"{field} must be a finite number")
    if not low <= value <= high or integer and int(value) != value:
        raise ValueError(f"{field} must be {'an integer ' if integer else ''}between {low} and {high}")
    return int(value) if integer else float(value)


def boolean(value, field):
    if isinstance(value, bool):
        return value
    if isinstance(value, str) and value.strip().casefold() in ("yes", "true", "no", "false"):
        return value.strip().casefold() in ("yes", "true")
    raise ValueError(field + " must be Yes or No")


def identifier(value):
    value = str(value or "").strip()
    if value.startswith("invasion."):
        value = value[9:]
    if not re.fullmatch(r"[a-z][a-z0-9_]{0,63}", value):
        raise ValueError("Short ID needs lowercase letters/numbers/underscores, starting with a letter")
    return "invasion." + value


def defaults():
    return {
        "schema": 1,
        "settings": {key: value for key, (value, _) in SETTINGS.items()},
        "schedule": [
            dict(min_loop=1, day=1, interval_min_s=240, interval_max_s=300, chance=0.15),
            dict(min_loop=1, day=2, interval_min_s=180, interval_max_s=240, chance=0.25),
            dict(min_loop=4, day=1, interval_min_s=150, interval_max_s=210, chance=0.30),
            dict(min_loop=4, day=2, interval_min_s=120, interval_max_s=180, chance=0.35),
        ],
        "entries": [{
            "id": "invasion.example_pillagers", "name": "Example Pillager Raid", "status": "DRAFT", "enabled": False,
            "weight": 1, "days": [1, 2], "min_loop": 1, "max_loop": 0, "max_per_expedition": 1,
            "cooldown_s": 600, "spawn_distance_m": 14, "timeout_s": 300,
            "description": "Disabled editing example: a patrol, then reinforcements.",
            "mechanics_notes": "Wave 2 begins after every required member of wave 1 is defeated.",
            "reward_notes": "Additional event rewards are ideas only in this version.", "notes": "Copy or replace this example; it does not enter automatic selection.",
            "waves": [dict(delay_s=0, notes="Opening patrol", actors=[dict(id="minecraft.pillager", count=4, notes="")]),
                      dict(delay_s=5, notes="Reinforcements", actors=[dict(id="minecraft.vindicator", count=2, notes="")])],
        }],
    }


def family(root, definitions, ancestry=(), companions=True):
    if root in ancestry or len(ancestry) > 12:
        raise ValueError("Cyclic/deep source family: " + root)
    if root not in definitions:
        raise ValueError("Unresolved enemy: " + root)
    d = definitions[root]
    if not d.get("spawnable") or str(d.get("status", "")).upper() not in AVAILABLE:
        raise ValueError(root + " is not an available source actor (" + str(d.get("status", "MISSING")) + ")")
    if d.get("encounter_role") in ("support", "summon", "phase") and not ancestry:
        raise ValueError(root + " is a source-owned helper, not an independent invasion enemy")
    if d.get("linked") or d.get("linked_companion") or d.get("attack_leader") or d.get("controller", {}).get("type") in ("hollow_knight", "hk", "silksong"):
        raise ValueError(root + " needs a dedicated event adapter")
    spawn = d.get("spawn", {})
    model = spawn.get("model", d.get("model", ""))
    if not re.fullmatch(r"c\d{4}", model or ""):
        raise ValueError(root + " has no usable Nightreign body")
    if 7500 <= int(model[1:]) <= 7999:
        raise ValueError(root + " is a Nightlord body requiring a complete encounter adapter")
    npc = spawn.get("npc_param", d.get("npc_param", 0))
    if not isinstance(npc, int) or npc <= 0:
        raise ValueError(root + " has no spawn NPC row")
    members = Counter({root: 1})
    path = (*ancestry, root)
    if companions:
        for companion in d.get("companions", []):
            members.update(family(companion["id"], definitions, path, False))
    if not d.get("single_source_phase") and d.get("successor", {}).get("id"):
        members.update(family(d["successor"]["id"], definitions, path, True))
    return members


def catalog(definitions):
    rows = []
    for id_, d in sorted(definitions.items(), key=lambda kv: (kv[1].get("source_game", ""), kv[1].get("display_name", kv[0]), kv[0])):
        try:
            members = family(id_, definitions)
            reason, ready, cost = "", True, sum(members.values())
        except (ValueError, KeyError, TypeError) as error:
            reason, ready, cost = str(error), False, 0
        name = d.get("display_name", id_)
        rows.append(dict(id=id_, label=f"{name} [{id_}]", game=d.get("source_game", "Unknown"), ready=ready,
                         reason=reason, status=d.get("status", "UNKNOWN"), family_cost=cost))
    return rows


def validate(document, definitions):
    if document.get("schema") != 1:
        raise ValueError("Unsupported invasion design schema")
    settings = document["settings"]
    boolean(settings["enabled"], "enabled")
    for key, low, high, integer in [("first_check_s", 0, 3600, False), ("global_cooldown_s", 0, 3600, False),
                                   ("failed_check_bonus", 0, 1, False), ("max_check_chance", 0, 1, False),
                                   ("max_events_per_expedition", 1, 100, True), ("max_events_per_day", 1, 100, True),
                                   ("max_active_actors", 1, 64, True)]:
        number(settings[key], key, low, high, integer)
    keys = set()
    for rule in document["schedule"]:
        loop = number(rule["min_loop"], "Minimum loop", 1, 100000, True)
        day = number(rule["day"], "Day", 1, 2, True)
        if (loop, day) in keys:
            raise ValueError("Duplicate schedule for a day/loop")
        keys.add((loop, day))
        low = number(rule["interval_min_s"], "Minimum check interval", 10, 3600)
        high = number(rule["interval_max_s"], "Maximum check interval", 10, 3600)
        if low > high:
            raise ValueError("Check interval minimum exceeds maximum")
        number(rule["chance"], "Check chance", 0, 1)
    if not {(1, 1), (1, 2)} <= keys:
        raise ValueError("Schedule requires Day 1 and Day 2 rules beginning at loop 1")
    ids, readiness = set(), {}
    for e in document["entries"]:
        id_ = identifier(e["id"])
        if id_ in ids:
            raise ValueError("Duplicate invasion ID: " + id_)
        ids.add(id_)
        if not e.get("name", "").strip() or e["status"] not in ("DRAFT", "READY", "SHELVED"):
            raise ValueError(id_ + " needs a name and DRAFT/READY/SHELVED status")
        enabled = boolean(e["enabled"], id_ + " Enabled")
        if enabled and e["status"] != "READY":
            raise ValueError(id_ + ": only READY invasions may be enabled")
        for key, low, high, integer in [("weight", .001, 100000, False), ("min_loop", 1, 100000, True),
                                       ("max_loop", 0, 100000, True), ("max_per_expedition", 1, 100, True),
                                       ("cooldown_s", 0, 86400, False), ("spawn_distance_m", 6, 24, False),
                                       ("timeout_s", 30, 3600, False)]:
            number(e[key], id_ + " " + key, low, high, integer)
        if e["max_loop"] and e["max_loop"] < e["min_loop"]:
            raise ValueError(id_ + ": Last loop precedes First loop")
        if not e["days"] or any(isinstance(d, bool) or d not in (1, 2) for d in e["days"]):
            raise ValueError(id_ + ": Days must be 1, 2, or 1,2")
        blockers = []
        if not e.get("waves"):
            blockers.append("No enemy waves authored")
        if len(e.get("waves", [])) > 32:
            blockers.append("At most 32 waves per invasion")
        for index, wave in enumerate(e.get("waves", []), 1):
            number(wave["delay_s"], id_ + f" wave {index} delay", 0, 600)
            cost = 0
            if not wave["actors"]:
                blockers.append(f"Wave {index} is empty")
            for a in wave["actors"]:
                try:
                    count = number(a.get("count"), id_ + " enemy count", 1, 64, True)
                    cost += count * sum(family(a.get("id", ""), definitions).values())
                except (ValueError, KeyError, TypeError) as error:
                    blockers.append(f"Wave {index}: {error}")
            if cost > settings["max_active_actors"]:
                blockers.append(f"Wave {index} needs {cost} source-family bodies; limit is {settings['max_active_actors']}")
        readiness[id_] = blockers
        if e["status"] == "READY" and blockers:
            raise ValueError(id_ + " is READY but incomplete: " + "; ".join(blockers))
    return readiness


def compile_document(document, definitions):
    readiness = validate(document, definitions)
    output = dict(schema=1, enabled=boolean(document["settings"]["enabled"], "enabled"), policy={k: v for k, v in document["settings"].items() if k != "enabled"},
                  schedule=deepcopy(document["schedule"]), entries=[])
    for key in ("max_events_per_expedition", "max_events_per_day", "max_active_actors"):
        output["policy"][key] = int(output["policy"][key])
    for rule in output["schedule"]:
        rule["min_loop"], rule["day"] = int(rule["min_loop"]), int(rule["day"])
    for source in document["entries"]:
        if readiness[source["id"]]:
            continue # preserve incomplete ideas in the authoring JSON/workbook
        entry = deepcopy(source)
        entry["enabled"] = boolean(entry["enabled"], entry["id"] + " enabled")
        for key in ("min_loop", "max_loop", "max_per_expedition"):
            entry[key] = int(entry[key])
        required, metadata, segments, rounds = {}, {}, [], []
        for index, wave in enumerate(entry.pop("waves")):
            cost = 0
            for a in wave["actors"]:
                members = family(a["id"], definitions)
                required[a["id"]] = dict(members)
                cost += a["count"] * sum(members.values())
                for member in members:
                    d = definitions[member]
                    spawn = d.get("spawn", {})
                    metadata[member] = dict(model=spawn.get("model", d.get("model", "")),
                                            npc=spawn.get("npc_param", d.get("npc_param", 0)),
                                            think=spawn.get("think_param", d.get("think_param", 0)))
            gate = dict(kind="start") if not index else dict(kind="cleared", segments=[index - 1])
            actors = [dict(id=a["id"], count=int(a["count"])) for a in wave["actors"]]
            segments.append(dict(index=index, round=index, gate=gate, delay_s=wave["delay_s"], actors=actors, family_cost=cost))
            rounds.append(dict(name=entry["name"], segments=[index]))
        entry["graph"] = dict(design=entry["id"], name=entry["name"], segments=segments, rounds=rounds,
                              required_members={k: list(v) for k, v in required.items()}, required_member_counts=required)
        entry["actor_contracts"] = metadata
        output["entries"].append(entry)
    output["authoring_sha256"] = hashlib.sha256(json.dumps(document, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
    output["compiled_utc"] = datetime.now(timezone.utc).isoformat()
    return output


def literal(cell, value):
    cell.value = value
    if isinstance(value, str):
        cell.data_type = "s"


def export_workbook(document, definitions, path):
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.worksheet.datavalidation import DataValidation
    from openpyxl.worksheet.table import Table, TableStyleInfo
    from openpyxl.workbook.defined_name import DefinedName
    wb = Workbook()
    wb.remove(wb.active)

    def sheet(name, headers, rows, editable=False, blanks=0):
        ws = wb.create_sheet(name)
        ws.append(headers)
        for row in [*rows, *[[None] * len(headers) for _ in range(blanks)]]:
            ws.append(row)
            for cell, value in zip(ws[ws.max_row], row):
                literal(cell, value)
        ws.freeze_panes = "C2" if len(headers) > 3 else "A2"
        ws.sheet_view.showGridLines = False
        ws.sheet_properties.pageSetUpPr.fitToPage = True
        for cell in ws[1]:
            cell.fill = PatternFill("solid", fgColor="173F45")
            cell.font = Font(color="FFFFFF", bold=True)
            cell.alignment = Alignment(wrap_text=True, vertical="center")
        ws.row_dimensions[1].height = 32
        for column in ws.columns:
            title = str(column[0].value)
            ws.column_dimensions[column[0].column_letter].width = 58 if any(k in title.lower() for k in ("notes", "description", "reason", "value", "enemy")) else 34 if title in ("Name", "Short ID", "Invasion ID", "Setting") else 22
        for row in ws.iter_rows(min_row=2):
            for cell in row:
                cell.alignment = Alignment(wrap_text=True, vertical="top")
                if editable:
                    cell.fill = PatternFill("solid", fgColor="FFF2CC")
        if ws.max_row > 1:
            table = Table(displayName="Inv" + name.replace(" ", ""), ref=ws.dimensions)
            table.tableStyleInfo = TableStyleInfo(name="TableStyleMedium2", showRowStripes=True)
            ws.add_table(table)
        return ws

    sheet("Start Here", ["Topic", "Instructions"], [
        ("Purpose", "Create invasions with enemies and multiple cleared waves. Edit yellow cells; save and close Excel, then run Apply Invasions.bat."),
        ("Add an invasion", "Add a row in Invasions. Give it a unique Short ID such as goblin_ambush, a name, and DRAFT status. Blank numeric cells use documented defaults."),
        ("Add enemies", "In Waves, use the same Short ID and wave number for enemies arriving together. Choose an Enemy from the dropdown or paste a registry ID from Enemy Reference. Counts must be explicit."),
        ("Waves", "Wave numbers start at 1 with no gaps. A later wave waits for all required bodies/phases of the previous wave to die, then waits its delay. Missing/unloaded enemies do not count as dead."),
        ("Activate", "Change Status to READY and Enabled to Yes only when the recipe is complete. The compiler rejects unresolved READY rows, missing actors and oversized waves. DRAFT and SHELVED rows never roll."),
        ("Weight", "Relative chance among eligible invasions AFTER a successful event check. Weight 2 is twice weight 1; this is not a percentage chance per run."),
        ("Days and loops", "Days accepts 1, 2, or 1,2. Last loop blank means unlimited. Loop means a completed three-day cycle followed by Continue."),
        ("Schedule", "Check intervals are in gameplay minutes. Chance is a percentage PER CHECK. Later-loop rules override earlier rules for the same day; Day 1 and Day 2 each need a loop-1 rule."),
        ("Repeated checks", "Three independent checks at 25% have about a 58% chance of at least one success before cooldown/limits. Settings controls failed-check bonuses and the chance cap."),
        ("Placement", "The live adapter requires visible grounded positions 6-24 m away, with limited height change. It defers when ground cannot be resolved; wall clearance is not a native collision sweep."),
        ("Mechanics and rewards", "Mechanics notes and Reward notes preserve ideas in plain language. They do not create executable mechanics, grant custom rewards or change stats. Source combat and existing native drops are retained."),
        ("Current runtime", "Custom actor invasions use the existing debug creation/controller path, verified solo flag required. Co-op is blocked until a replicated native event adapter exists. Original seeded vanilla events remain separate; custom checks wait while known vanilla events are active."),
        ("Save and reload", "Runtime randomness and check outcomes are saved independently of the map seed. A process restart interrupts an active debug invasion; it does not replay or award it."),
        ("Files", "Apply Invasions.bat imports into data/poopreign/invasions.json and compiles invasions_runtime.json. This does not rebuild the DLL. The runtime picks up the file while idle; F1 has invasion status and reload controls."),
        ("Examples", "The shipped example is a disabled draft. Replace it or copy it with a new Short ID. No automatic invasions occur until you enable a complete READY recipe."),
    ])
    rows = [[e["id"][9:], e["name"], e["status"], "Yes" if e["enabled"] else "No", e["weight"], "1 and 2" if e["days"] == [1, 2] else str(e["days"][0]),
             e["min_loop"], e["max_loop"] or None, e["max_per_expedition"], e["cooldown_s"] / 60,
             e["spawn_distance_m"], e["timeout_s"] / 60, e.get("description", ""), e.get("mechanics_notes", ""), e.get("reward_notes", ""), e.get("notes", "")]
            for e in document["entries"]]
    ws = sheet("Invasions", HEADERS, rows, True, 24)

    def validation(ws, column, formula, kind="list", maximum=None):
        dv = DataValidation(type=kind, formula1=formula, formula2=maximum, operator="between" if kind != "list" else None, allow_blank=True)
        dv.showErrorMessage = True
        dv.errorTitle, dv.error = "Invalid invasion value", "Choose a listed value or enter a value in the allowed range."
        ws.add_data_validation(dv)
        dv.add(f"{column}2:{column}10000")

    validation(ws, "C", '"DRAFT,READY,SHELVED"')
    validation(ws, "D", '"No,Yes"')
    validation(ws, "F", '"1,2,1 and 2"')
    validation(ws, "E", "0.001", "decimal", "100000")
    for col in ("G", "H", "I"):
        validation(ws, col, "1", "whole", "100000" if col != "I" else "100")
    validation(ws, "K", "6", "decimal", "24")
    waves = []
    for e in document["entries"]:
        for index, wave in enumerate(e.get("waves", []), 1):
            for a in wave["actors"]:
                d = definitions.get(a["id"], {})
                label = f"{d.get('display_name', a['id'])} [{a['id']}]" if d else a["id"]
                waves.append([e["id"][9:], index, wave["delay_s"], label, a.get("count"), a.get("notes", ""), wave.get("notes", "")])
    wave_sheet = sheet("Waves", WAVE_HEADERS, waves, True, 48)
    validation(wave_sheet, "B", "1", "whole", "32")
    validation(wave_sheet, "C", "0", "decimal", "600")
    validation(wave_sheet, "E", "1", "whole", "64")
    references = catalog(definitions)
    sheet("Enemy Reference", ["Enemy", "Game", "Registry ID", "Available for invasion", "Reason if held", "Source status", "Family bodies"],
          [[r["label"], r["game"], r["id"], "Yes" if r["ready"] else "No", r["reason"], r["status"], r["family_cost"]] for r in references])
    lists = wb.create_sheet("Dropdown Lists")
    labels = [r["label"] for r in references if r["ready"]]
    for label in labels:
        lists.append([label])
    lists.sheet_state = "hidden"
    name = DefinedName("InvasionEnemies", attr_text=f"'Dropdown Lists'!$A$1:$A${max(1, len(labels))}")
    wb.defined_names.add(name)
    validation(wave_sheet, "D", "=InvasionEnemies")
    sheet("Schedule", SCHEDULE_HEADERS,
          [[r["min_loop"], r["day"], r["interval_min_s"] / 60, r["interval_max_s"] / 60, r["chance"] * 100] for r in document["schedule"]], True, 8)
    sheet("Settings", ["Setting", "Value", "Description"], [[key, document["settings"][key], description] for key, (_, description) in SETTINGS.items()], True)
    readiness = validate(document, definitions)
    sheet("Validation", ["Invasion", "Current authoring check"], [[e["name"], "; ".join(readiness[e["id"]]) or "Recipe compiles; selection still requires READY and Enabled=Yes"] for e in document["entries"]])
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    wb.save(path)


def import_workbook(path, definitions, prior=None):
    from openpyxl import load_workbook
    wb = load_workbook(path, data_only=False)

    def rows(sheet, headers):
        ws = wb[sheet]
        if [c.value for c in ws[1]][:len(headers)] != headers:
            raise ValueError(sheet + " headers changed; retain the column headings")
        for line, cells in enumerate(ws.iter_rows(min_row=2, max_col=len(headers)), 2):
            values = [c.value for c in cells]
            if all(v is None or v == "" for v in values):
                continue
            for cell in cells:
                if cell.data_type == "f":
                    raise ValueError(f"{sheet}!{cell.coordinate}: formulas are not supported in editable fields")
            yield line, dict(zip(headers, values))

    doc = deepcopy(prior or defaults())
    prior_entries = {e["id"]: e for e in doc["entries"]}
    entries = []
    def default(row, key, value):
        return value if row.get(key) is None or row.get(key) == "" else row[key]
    for line, row in rows("Invasions", HEADERS):
        try:
            id_ = identifier(row["Short ID"])
            entry = deepcopy(prior_entries.get(id_, {}))
            days = str(default(row, "Days", "1,2")).strip().casefold().replace(" and ", ",")
            days = sorted(set(int(d.strip()) for d in days.split(",")))
            entry.update(id=id_, name=str(row["Name"] or ""), status=str(default(row, "Status", "DRAFT")).strip().upper(),
                         enabled=boolean(default(row, "Enabled", "No"), "Enabled"), weight=default(row, "Weight", 1), days=days,
                         min_loop=default(row, "First loop", 1), max_loop=default(row, "Last loop", 0),
                         max_per_expedition=default(row, "Max per expedition", 1), cooldown_s=number(default(row, "Repeat cooldown (min)", 10), "Repeat cooldown", 0, 1440) * 60,
                         spawn_distance_m=default(row, "Spawn distance (m)", 14), timeout_s=number(default(row, "Time limit (min)", 5), "Time limit", .5, 60) * 60,
                         description=row["Description"] or "", mechanics_notes=row["Mechanics notes"] or "", reward_notes=row["Reward notes"] or "", notes=row["Notes"] or "", waves=[])
            entries.append(entry)
        except (ValueError, TypeError) as error:
            raise ValueError(f"Invasions row {line}: {error}") from error
    by_id = {e["id"]: e for e in entries}
    if len(by_id) != len(entries):
        raise ValueError("Duplicate invasion IDs")
    grouped = {}
    for line, row in rows("Waves", WAVE_HEADERS):
        id_ = identifier(row["Invasion ID"])
        if id_ not in by_id:
            raise ValueError(f"Waves row {line}: unknown invasion {id_}")
        wave = number(row["Wave"], "Wave", 1, 32, True)
        key = id_, wave
        raw_delay = row["Delay after previous wave (s)"]
        delay = number(0 if raw_delay is None or raw_delay == "" else raw_delay, "Wave delay", 0, 600)
        explicit_delay = raw_delay is not None and raw_delay != ""
        if key in grouped and explicit_delay and grouped[key]["explicit_delay"] and grouped[key]["delay_s"] != delay:
            raise ValueError(f"Waves row {line}: rows in one wave must have the same delay")
        if key in grouped and row["Wave notes"] and grouped[key]["notes"] and grouped[key]["notes"] != row["Wave notes"]:
            raise ValueError(f"Waves row {line}: rows in one wave must have the same Wave notes")
        spec = grouped.setdefault(key, dict(delay_s=delay, actors=[], notes=row["Wave notes"] or "", explicit_delay=explicit_delay))
        if explicit_delay:
            spec["delay_s"], spec["explicit_delay"] = delay, True
        if row["Wave notes"]:
            spec["notes"] = row["Wave notes"]
        enemy = str(row["Enemy"] or "")
        match = re.search(r"\[([^\[\]]+)\]$", enemy)
        actor = match.group(1) if match else enemy.strip()
        spec["actors"].append(dict(id=actor, count=row["Count"], notes=row["Notes"] or ""))
    for id_, entry in by_id.items():
        waves = sorted((n, w) for (owner, n), w in grouped.items() if owner == id_)
        if waves and [n for n, _ in waves] != list(range(1, len(waves) + 1)):
            raise ValueError(id_ + ": Wave numbers must start at 1 with no gaps")
        entry["waves"] = [{k: v for k, v in w.items() if k != "explicit_delay"} for _, w in waves]
    schedule = []
    for _, row in rows("Schedule", SCHEDULE_HEADERS):
        schedule.append(dict(min_loop=number(row["Minimum loop"], "Minimum loop", 1, 100000, True), day=number(row["Day"], "Day", 1, 2, True),
                             interval_min_s=number(row["Check interval min (min)"], "Minimum interval", 1 / 6, 60) * 60,
                             interval_max_s=number(row["Check interval max (min)"], "Maximum interval", 1 / 6, 60) * 60,
                             chance=number(row["Chance (%)"], "Chance", 0, 100) / 100))
    settings = {}
    for _, row in rows("Settings", ["Setting", "Value", "Description"]):
        key = row["Setting"]
        if key not in SETTINGS or key in settings:
            raise ValueError("Unknown/duplicate setting: " + str(key))
        settings[key] = boolean(row["Value"], key) if key == "enabled" else row["Value"]
    if settings.keys() != SETTINGS.keys():
        raise ValueError("Settings rows are missing")
    doc.update(entries=entries, schedule=schedule, settings=settings)
    validate(doc, definitions)
    return doc


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("export", "import", "compile", "apply", "validate"))
    parser.add_argument("--workbook", type=Path, default=WORKBOOK)
    parser.add_argument("--refresh", action="store_true")
    args = parser.parse_args()
    definitions = universal_pools.definitions()
    document = universal_pools.read(DESIGNS) if DESIGNS.exists() else defaults()
    if args.action == "export":
        if args.workbook.exists():
            if not args.refresh:
                raise SystemExit("Existing workbook retained. Use import/apply for edits; export --refresh first imports and backs up your workbook.")
            document = import_workbook(args.workbook, definitions, document)
            backup(args.workbook)
        export_workbook(document, definitions, args.workbook)
        if not DESIGNS.exists() or args.refresh:
            backup(DESIGNS)
            write(DESIGNS, document)
        print(args.workbook)
        return
    if args.action in ("import", "apply"):
        document = import_workbook(args.workbook, definitions, document)
    runtime = compile_document(document, definitions)
    if args.action in ("import", "apply"):
        backup(DESIGNS)
        write(DESIGNS, document)
    if args.action in ("compile", "apply"):
        backup(RUNTIME)
        write(RUNTIME, runtime)
    print(json.dumps(dict(designs=len(document["entries"]), compiled=len(runtime["entries"]),
                          automatically_enabled=sum(e["enabled"] and e["status"] == "READY" for e in runtime["entries"]),
                          runtime=str(RUNTIME), note="Vanilla event tables and DLL unchanged by this command.")))


if __name__ == "__main__":
    try:
        main()
    except (ValueError, KeyError, OSError) as error:
        raise SystemExit("Invasions not applied: " + str(error)) from error
