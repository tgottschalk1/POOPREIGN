"""Transfer accepted v8 ideas into disabled custom final Nightlord designs.

Metadata/workbook operation only. Does not compile a native package, test, build,
install or launch the game. The original workbook is read without modification.
"""
import argparse
from copy import deepcopy
from datetime import datetime
import json
from pathlib import Path
import re
import shutil

from openpyxl import load_workbook

import encounter_specs
import nightlord_designs as nd
import nightlord_workbook
import universal_pools
from difficulty import ROOT, read

SOURCE = ROOT / "docs/Poopreign_Encounter_Ratings_and_Enemy_Groups_v8 (1).xlsx"
LEGACY_POOL = ROOT / "data/poopreign/pools/encounters.json"
LEGACY_STATUS = ROOT / "data/poopreign/encounter_status.json"


def slug(value):
    return re.sub(r"[^a-z0-9]+", "_", value.lower()).strip("_")


def records(workbook, sheet):
    rows = workbook[sheet].iter_rows(values_only=True)
    headers = next(rows)
    for index, values in enumerate(rows, 2):
        if values and values[0] is not None:
            yield index, dict(zip(headers, values))


def selected_rows(workbook, scope):
    for sheet in ("Night Bosses", "Enemy Groups and POI Bosses"):
        for index, row in records(workbook, sheet):
            status = str(row.get("Status", row.get("Implementation Status", ""))).upper()
            approved = "APPROVED" in status and "NOT SELECTED" not in status
            selected = "SELECTED IDEA" in status and "NOT SELECTED" not in status
            if sheet != "Night Bosses" and scope != "all":
                continue
            if approved or (scope != "approved" and selected):
                yield sheet, index, row


def migrate(scope):
    wb = load_workbook(SOURCE, read_only=True, data_only=True)
    specs = {(s["sheet"], s["name"]): s for s in encounter_specs.ALL}
    special = {r["Encounter"]: r for _, r in records(wb, "Special Encounter Rules")}
    dlc = {r["Encounter"]: r for _, r in records(wb, "DLC Approved Encounter Specs")}
    doc = read(nd.DESIGNS)
    existing = {d["id"] for d in doc["entries"]}
    additions = []
    for sheet, index, row in selected_rows(wb, scope):
        name = row.get("Encounter", row.get("Enemy Group"))
        spec = specs[sheet, name]
        id_ = nd.PREFIX + slug(name)
        if id_ in existing:
            continue  # Do not overwrite subsequent owner edits on a repeat run.
        original_rating = row.get("Difficulty", row.get("Group Difficulty"))
        prefix = "night" if sheet == "Night Bosses" else "group"
        source = dict(workbook=SOURCE.relative_to(ROOT).as_posix(), sheet=sheet, row=index,
                      encounter_id=prefix + "." + slug(name), difficulty=original_rating,
                      status=row.get("Status", row.get("Implementation Status")),
                      composition=row.get("Composition", ""), original_pools=spec["pools"],
                      original_row=row, structured_recipe=deepcopy(spec))
        if name in special:
            source["special_encounter_rules"] = special[name]
        if name in dlc:
            source["dlc_approved_spec"] = dlc[name]
        stages = [dict(deepcopy(s), phase="pre_boss") for s in spec.get("pre", [])]
        stages += [dict(deepcopy(s), phase="main") for s in spec["main"]]
        rules = ["Preserve the source's pre-boss/main phase boundaries, full encounters, successors and companions. Do not substitute missing actors or invent unspecified counts/timing."]
        rules += [str(v) for k, v in special.get(name, {}).items() if k not in ("Encounter", "Placement")]
        if spec.get("notes"):
            rules.append(spec["notes"])
        if any(s.get("interpreted") for s in stages):
            rules.append("Half-health 'joins later' triggers are inherited interpretations, not newly approved exact timing; retain this integration hold.")
        notes = [f"Owner requested transfer of accepted ideas to final/day-3 Nightlords. Source: {sheet}, row {index}; original placement {', '.join(spec['pools'])} is historical."]
        if original_rating > 10:
            notes.append(f"Original difficulty {original_rating} retained in Source Archive; transferred score capped at 10 on the shared 1-10 scale, without changing the fight.")
        if row.get("Notes"):
            notes.append(row["Notes"])
        additions.append(dict(id=id_, name=name, difficulty=min(10, original_rating), weight=1,
                              status="APPROVED", arena="Final Nightlord arena (adapter pending)",
                              description=row.get("Composition", ""), special_rules="\n".join(rules),
                              notes="\n".join(notes), rating_basis="owner_workbook_rating_capped_to_shared_1_10_scale",
                              source=source, stages=stages))
    wb.close()
    if not additions:
        print("No new accepted source ideas to transfer; existing owner edits preserved.")
        return
    backup = ROOT / "backups" / ("nightlord_idea_transfer_" + datetime.now().strftime("%Y%m%d_%H%M%S_%f"))
    for path in (SOURCE, nd.DESIGNS, nd.POOL, nd.WORKBOOK, LEGACY_POOL, LEGACY_STATUS,
                 ROOT / "docs/POOPREIGN_ENCOUNTER_STATUS.md", ROOT / "docs/Nightreign_Spawn_Difficulty.xlsx"):
        if path.exists():
            target = backup / path.relative_to(ROOT)
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(path, target)
    doc["entries"].extend(additions)
    doc["policy"]["comment"] = "Owner-approved final/day-3 designs transferred from accepted v8 ideas. Original rows/recipes retained; no vanilla fallback. Approval is design approval only; final arena/menu/completion adapter remains pending."
    pool = nd.pool_document(doc, universal_pools.definitions())
    nightlord_workbook.write(nd.DESIGNS, doc)
    nightlord_workbook.write(nd.POOL, pool)

    # Reserve moved source identities outside runtime entries immediately. The
    # metadata generator applies the same transfer map on all future refreshes.
    transfers = nd.legacy_transfers()
    legacy = read(LEGACY_POOL)
    remaining, archived = [], list(legacy.get("transferred", []))
    for entry in legacy["entries"]:
        if entry["id"] in transfers:
            entry.update(enabled=False, status="MOVED_TO_CUSTOM_NIGHTLORD", migrated_to=transfers[entry["id"]])
            archived.append(entry)
        else:
            remaining.append(entry)
    legacy.update(entries=remaining, transferred=archived)
    legacy["comment"] += " Transferred accepted designs are archived outside selectable entries; see Nightreign_Custom_Nightlords.xlsx."
    LEGACY_POOL.write_text(json.dumps(legacy, indent=1, ensure_ascii=False) + "\n", encoding="utf8")
    status = read(LEGACY_STATUS)
    for entry in status:
        if entry["id"] in transfers:
            entry.update(status="MOVED_TO_CUSTOM_NIGHTLORD", pools=["custom_nightlord"], migrated_to=transfers[entry["id"]])
            entry["notes"] += f" Moved to {entry['migrated_to']}; final adapter pending. Original placement is historical."
    LEGACY_STATUS.write_text(json.dumps(status, indent=1, ensure_ascii=False) + "\n", encoding="utf8")
    # Report writer only: no encounter build, coverage validator or tests.
    from build_encounters import write_report
    write_report(status)
    nightlord_workbook.export(nd.WORKBOOK)
    print(json.dumps(dict(transferred=len(additions), total_designs=len(doc["entries"]),
                          selectable_custom_fights=len(pool["entries"]),
                          backup=backup.relative_to(ROOT).as_posix(), scope=scope)))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scope", choices=("all", "night", "approved"), required=True,
                        help="all: approved/selected including POI; night: approved/selected Night Bosses; approved: explicitly APPROVED Night Bosses only")
    migrate(parser.parse_args().scope)
