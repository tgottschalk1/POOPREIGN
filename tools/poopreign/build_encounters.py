"""Build POOPREIGN's encounter pools and dependency report from the design workbook specs.

    tools/.venv/Scripts/python.exe tools/poopreign/build_encounters.py

Inputs: tools/poopreign/encounter_specs.py (the structured reading of the workbook), the workbook itself
(docs/Poopreign_Encounter_Ratings_and_Enemy_Groups_v8 (1).xlsx: every approved row must have a spec - coverage check),
the Boss Lab registry (data/enemies.json + bosses/*/boss.json).
Outputs:
  data/poopreign/pools/encounters.json   runtime entries (spawn.type "encounter"); only IMPLEMENTED ones are enabled -
                                         every other status has zero selection probability
  docs/POOPREIGN_ENCOUNTER_STATUS.md     every approved encounter: status, missing actors, unverified actors, notes
  data/poopreign/encounter_status.json   the same, machine-readable

Statuses:
  IMPLEMENTED            every actor is registered and usable (PLAYABLE / EXISTING / IMPLEMENTED_PENDING_USER_TEST)
  PENDING_DEPENDENCIES   an actor / mechanic is not imported (named in `missing`)
  PENDING_VERIFICATION   every actor is registered but some are not certified usable (status PARTIAL)
  PENDING_DESIGN         the workbook names a wave without its count / exact composition (never invented here)
Re-run after every import: encounters whose actors became available switch to IMPLEMENTED automatically.
"""
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(Path(__file__).resolve().parent))
import encounter_specs as specs  # noqa: E402
import nightlord_designs  # noqa: E402

WORKBOOK = ROOT / "docs/Poopreign_Encounter_Ratings_and_Enemy_Groups_v8 (1).xlsx"
USABLE = {"PLAYABLE", "EXISTING", "IMPLEMENTED_PENDING_USER_TEST", "COMPLETE"}


def slug(text):
    s = re.sub(r"[^a-z0-9]+", "_", text.lower()).strip("_")
    return s


def registry():
    entries = {e["id"]: e for e in json.loads((ROOT / "data/enemies.json").read_text())["entries"]}
    out = {}
    for f in ROOT.glob("bosses/*/*/boss.json"):
        try:
            b = json.loads(f.read_text())
        except json.JSONDecodeError:
            continue  # hand-edited files with comments: the catalog entry still describes them
        out[b["id"]] = {"status": b.get("status"), "spawnable": b.get("spawnable", False), "definition": f.relative_to(ROOT).as_posix()}
    for id_, e in entries.items():  # the merged catalog is authoritative for status / spawnable
        out[id_] = {"status": (e.get("status") or "").upper(), "spawnable": e.get("spawnable", False),
                    "definition": e.get("definition") or out.get(id_, {}).get("definition")}
    for v in out.values():
        v["status"] = (v.get("status") or "").upper()
    return out


def approved_workbook_rows():
    """(sheet, name) of every row the workbook approves - each must have a spec."""
    import openpyxl
    wb = openpyxl.load_workbook(WORKBOOK, data_only=True)
    rows = []
    for sheet in ("Night Bosses", "Field Bosses", "Regular Enemies", "Enemy Groups and POI Bosses"):
        ws = wb[sheet]
        header = [str(c or "") for c in next(ws.iter_rows(values_only=True))]
        for r in list(ws.iter_rows(values_only=True))[1:]:
            if not r or not r[0]:
                continue
            rec = dict(zip(header, [str(c or "") for c in r]))
            if "NOT SELECTED" in " ".join(rec.values()):
                continue
            rows.append((sheet, rec[header[0]].strip(), rec))
    return rows


def walk_actors(stages):
    for st in stages:
        for a in st["actors"]:
            yield a
        for b in st.get("branches", []):
            for a in b["spawn"]:
                yield a


def build():
    reg = registry()
    specs_by_key = {(e["sheet"], e["name"]): e for e in specs.ALL}
    workbook_rows = approved_workbook_rows()
    workbook = {(s,n): rec for s,n,rec in workbook_rows}
    missing_specs = [(s, n) for s, n, _ in workbook_rows if (s, n) not in specs_by_key]
    if missing_specs:
        raise SystemExit(f"workbook rows without a spec: {missing_specs}")
    # the bosses the whole approved design names: Performance Test's roster
    boss_names = set()
    for e in specs.NIGHT + specs.FIELD:
        for a in walk_actors(e["main"]):
            if "id" in a:
                boss_names.add(("id", a["id"]))
            elif "missing" in a:
                boss_names.add(("missing", a["missing"].split(" (")[0]))
    transfers = nightlord_designs.legacy_transfers()
    entries, transferred, report = [], [], []
    for e in specs.ALL:
        record = workbook.get((e["sheet"],e["name"]), {})
        # Ratings are read from the workbook, not a second editable copy in the
        # structured composition specs. DLC Approved Specs remain in the spec
        # when an encounter has no row in these four roster sheets.
        rating = next((record[k] for k in ("Difficulty","Enemy Difficulty","Group Difficulty") if record.get(k)), e["difficulty"])
        rating = float(rating)
        eid = {"Night Bosses": "night", "Field Bosses": "field", "Regular Enemies": "enemy", "Enemy Groups and POI Bosses": "group"}[e["sheet"]] + "." + slug(e["name"])
        stages_pre = [dict(s, phase="pre_boss") for s in e.get("pre", [])]
        stages_main = [dict(s, phase="main") for s in e["main"]]
        missing, unverified, design, required = [], [], [], []
        for a in walk_actors(stages_pre + stages_main):
            if "missing" in a:
                missing.append(a["missing"] + (f" x{a['count']}" if a.get("count") else ""))
            elif "unspecified" in a:
                design.append(a["unspecified"])
            elif "roster" in a:
                for kind, v in sorted(boss_names):
                    if kind == "missing":
                        missing.append(f"{v} (Performance Test roster)")
                    else:
                        required.append(v)
            else:
                required.append(a["id"])
                r = reg.get(a["id"])
                if not r or not r.get("spawnable"):
                    missing.append(f"{a['id']} (not a spawnable registry entry)")
                elif r.get("status") not in USABLE:
                    unverified.append(f"{a['id']} [{r.get('status')}]")
        missing, unverified, design = sorted(set(missing)), sorted(set(unverified)), sorted(set(design))
        status = "PENDING_DEPENDENCIES" if missing else "PENDING_DESIGN" if design else "PENDING_VERIFICATION" if unverified else "IMPLEMENTED"
        interpreted = any(s.get("interpreted") for s in stages_main)
        category = e.get("category") or ("field_boss" if e["sheet"] == "Field Bosses" else "night")
        entry = {"id": eid, "name": e["name"], "source": "POOPREIGN design workbook v8", "pools": e["pools"], "difficulty": rating,
                 "weight": e.get("weight", 100), "enabled": status == "IMPLEMENTED", "category": category, "status": status,
                 **({"health_bar": e["health_bar"]} if e.get("health_bar") else {}),
                 **({"meta": True} if e.get("meta") else {}),
                 "spawn": {"type": "encounter", "stages": [s for s in stages_pre + stages_main]},
                 "requires": sorted(set(required)), "workbook": {"sheet": e["sheet"], **({"idea": e["idea"]} if e.get("idea") else {})}}
        if e.get("notes"):
            entry["notes"] = e["notes"]
        origins = sorted({a["id"].split(".")[0] for a in walk_actors(stages_pre + stages_main) if "id" in a})
        entry["settings"] = {"theme": origins[0] if len(origins) == 1 else "mixed",
                             "authored_mixed": len(origins) > 1,
                             "origins": origins,
                             "leader": e.get("leader") or "clear entire group"}
        # The workbook distinguishes primary objectives from their guards.
        # Preserve every authored actor, but only objective members gate grace.
        leader = entry["settings"]["leader"]
        required_ids = {a["id"] for a in walk_actors(stages_pre + stages_main) if "id" in a}
        if leader in required_ids:
            required_ids = {leader}
        elif leader == "group: clear all Creepers":
            required_ids = {"minecraft.creeper"}
        elif leader == "group: defeat all Endermen":
            required_ids = {"minecraft.enderman"}
        for a in walk_actors(stages_pre + stages_main):
            if "id" in a:
                a["required"] = a["id"] in required_ids
        # Preliminary waves always gate the main encounter in full, regardless
        # of the main fight's leader-only completion rule.
        for a in walk_actors(stages_pre):
            if "id" in a:
                a["required"] = True
        entry["settings"]["completion"] = {"required_ids": sorted(required_ids), "basis": "workbook primary target / leader; otherwise clear entire group"}
        # Runtime placement uses the native POI's actual ground positions.
        # Preserve every authored count and stage, including the original leader.
        target = transfers.get(eid)
        if target:
            entry.update(enabled=False, status="MOVED_TO_CUSTOM_NIGHTLORD", migrated_to=target)
            transferred.append(entry)
        else:
            entries.append(entry)
        report.append({"id": eid, "name": e["name"], "sheet": e["sheet"], "pools": e["pools"], "difficulty": e["difficulty"], "status": status,
                       "missing": missing, "unverified": unverified, "design": design, "required": sorted(set(required)),
                       "interpreted": interpreted, "notes": e.get("notes", "")})
        report[-1]["difficulty"] = rating
        if target:
            report[-1].update(status="MOVED_TO_CUSTOM_NIGHTLORD", pools=["custom_nightlord"], migrated_to=target)
            report[-1]["notes"] += f" Moved to {target}; final adapter pending. Original placement is historical."
    import authored_encounters
    entries += authored_encounters.entries()
    (ROOT / "data/poopreign/pools/encounters.json").write_text(json.dumps({
        "comment": "Generated by tools/poopreign/build_encounters.py from tools/poopreign/encounter_specs.py (the design workbook). "
                   "Only IMPLEMENTED entries are enabled; re-run after every import. Transferred designs are archived outside selectable entries.", "entries": entries, "transferred": transferred}, indent=1, ensure_ascii=False) + "\n")
    (ROOT / "data/poopreign/encounter_status.json").write_text(json.dumps(report, indent=1, ensure_ascii=False) + "\n")
    write_report(report)
    counts = {}
    for r in report:
        counts[r["status"]] = counts.get(r["status"], 0) + 1
    print(f"{len(report)} approved encounters: {counts}")
    return report


def write_report(report):
    from collections import Counter
    counts = Counter(r["status"] for r in report)
    missing = Counter(m.split(" x")[0].split(" (")[0] for r in report for m in r["missing"])
    lines = ["# POOPREIGN encounter status", "",
             "Generated by `tools/poopreign/build_encounters.py` from the design workbook "
             "(`docs/Poopreign_Encounter_Ratings_and_Enemy_Groups_v8 (1).xlsx`, read through `tools/poopreign/encounter_specs.py`). "
             "Re-run it after every import. Transferred designs are reserved for custom final Nightlords and cannot return to ordinary pools when dependencies become available.", "",
             f"**{len(report)} approved encounters**: " + ", ".join(f"{k} {v}" for k, v in sorted(counts.items())), "",
             "Statuses: IMPLEMENTED = every actor registered and usable (selectable in game); PENDING_DEPENDENCIES = an actor or mechanic "
             "is not imported; PENDING_VERIFICATION = every actor registered, some not certified usable (DS1 `PARTIAL`); PENDING_DESIGN = the "
             "workbook names a wave without its count / exact composition; MOVED_TO_CUSTOM_NIGHTLORD = historical source row, reserved for the separate final-fight design workbook. Only IMPLEMENTED encounters can be selected.", "",
             "## Missing actors (what would unlock the most encounters)", "", "| Actor | Encounters waiting |", "|---|---|"]
    lines += [f"| {k} | {v} |" for k, v in missing.most_common()]
    for sheet in ("Night Bosses", "Field Bosses", "Regular Enemies", "Enemy Groups and POI Bosses"):
        lines += ["", f"## {sheet}", "", "| Encounter | ID | Pool | Rating | Status | Missing | Unverified / needs design | Notes |", "|---|---|---|---|---|---|---|---|"]
        for r in [r for r in report if r["sheet"] == sheet]:
            extra = "; ".join(r["unverified"] + [f"count not given: {d}" for d in r["design"]])
            notes = (r["notes"] + (" Interpreted trigger ('joins later / midfight' = at half health)." if r["interpreted"] else "")).strip()
            lines.append(f"| {r['name']} | `{r['id']}` | {', '.join(r['pools'])} | {r['difficulty']} | {r['status']} | {'; '.join(r['missing']) or '-'} | "
                         f"{extra or '-'} | {notes.replace('|', '/') or '-'} |")
    (ROOT / "docs/POOPREIGN_ENCOUNTER_STATUS.md").write_text("\n".join(lines) + "\n")


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description="Build POOPREIGN encounter pools from the design workbook specs.")
    parser.add_argument("--workbook", type=Path, default=WORKBOOK,
                        help="design workbook to check the specs against (an updated owner sheet; default: %(default)s)")
    WORKBOOK = parser.parse_args().workbook.resolve()
    build()
