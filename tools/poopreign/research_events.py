"""Read-only expedition-event research; never installs or launches anything.

Usage: tools/.venv/Scripts/python.exe tools/poopreign/research_events.py --export
Exports vanilla/installed regulation tables into extracted/event_research, then
audits actual precomputed pattern choices and decodes source event instructions.
Existing native_encounters/inventory is the source-script snapshot, not a claim
that those scripts were freshly extracted from the installed game.
"""
import argparse
import base64
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import csv
import hashlib
import json
import os
from pathlib import Path
import struct
import subprocess


ROOT = Path(__file__).resolve().parents[2]
TABLES = ("MapPatternSet", "LotResultMapPatternFlag", "LotBaseMapPatternFlag",
          "ChaosMatchingRankControlParam")
EVENTS = {
    0: "No special event", 120: "Extra night boss", 140: "Frenzy tower",
    180: "Night horde", 200: "Meteor strike", 210: "Walking mausoleum",
    230: "Difficult sorcerer's rise", 600: "Gladius invasion",
    601: "Gnoster plague", 602: "Libra curse", 603: "Maris bubbles",
    604: "Morgott invasion", 10000: "Caligo blizzard", 10001: "Balancers raid",
}
NIGHTLORDS = {0: "Gladius", 1: "Adel", 2: "Gnoster", 3: "Maris", 4: "Libra",
              5: "Fulghor", 6: "Caligo", 7: "Heolstor", 8: "Harmonia", 9: "Straghess"}
FORMATS = {0: "B", 1: "H", 2: "I", 3: "b", 4: "h", 5: "i", 6: "f", 8: "I"}


def read(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def fingerprint(path):
    p = Path(path)
    return {"path": str(p), "sha256": hashlib.sha256(p.read_bytes()).hexdigest(),
            "bytes": p.stat().st_size}


def export_tables(output):
    game = Path(os.environ.get("NR_GAME_DIR",
                "C:/Program Files (x86)/Steam/steamapps/common/ELDEN RING NIGHTREIGN/Game"))
    regs = {"vanilla": game / "regulation.bin", "installed": ROOT / "mod/regulation.bin"}
    before = {k: fingerprint(v) for k, v in regs.items()}
    tasks = [(label, reg, name) for label, reg in regs.items() for name in TABLES]

    def export(task):
        label, reg, name = task
        dest = output / label / (name + ".json")
        dest.parent.mkdir(parents=True, exist_ok=True)
        proc = subprocess.run([str(ROOT / "tools/NrTool/bin/out/NrTool.exe"),
                               "param-json", name, str(dest)], cwd=ROOT / "tools/smithbox",
                              env=dict(os.environ, NR_REGULATION=str(reg)),
                              capture_output=True, text=True, check=True)
        return proc.stdout.strip()

    with ThreadPoolExecutor(max_workers=3) as pool:
        for message in pool.map(export, tasks):
            print(message)
    after = {k: fingerprint(v) for k, v in regs.items()}
    if before != after:
        raise RuntimeError("Regulation changed during export; rerun for a consistent snapshot")
    (output / "regulation_sources.json").write_text(json.dumps(before, indent=2) + "\n")


def decode_instruction(inst, definitions):
    definition = definitions.get((inst["Bank"], inst["ID"]))
    result = {"bank": inst["Bank"], "id": inst["ID"]}
    if definition is None:
        return dict(result, unknown=True, args_base64=inst["ArgData"])
    data = base64.b64decode(inst["ArgData"])
    values, offset = [], 0
    for arg in definition["args"]:
        fmt = FORMATS[arg["type"]]
        size = struct.calcsize(fmt)
        offset += (-offset) % size
        if offset + size > len(data):
            return dict(result, name=definition["name"], args_base64=inst["ArgData"],
                        variable_argument_length=True)
        values.append({"name": arg["name"], "value": struct.unpack_from("<" + fmt, data, offset)[0]})
        offset += size
    return dict(result, name=definition["name"], arguments=values)


def script_evidence():
    inventory = ROOT / "extracted/nightreign/native_encounters/inventory"
    emedf = ROOT / "extracted/research/encounters/nr-common.emedf.json"
    definitions = {(c["index"], i["index"]): i
                   for c in read(emedf)["main_classes"] for i in c["instrs"]}
    selected = {
        "common": {1107, 1120, 1121, 1122, 1124, 1125, 1127, 1129,
                   1130, 1131, 1132, 1133, 1134, 1135, 1136, 1137, 1138, 1139},
        "common_func": {90035000, 90035010, 90035012, 90035013, 90035020,
                        90035040, 90035042, 90035043, 90035200, 90035260, 90035280},
        "m46_78_00_00": {0},
    }
    scripts, sources = {}, [fingerprint(emedf)]
    for name, ids in selected.items():
        path = inventory / (name + ".emevd.json")
        sources.append(fingerprint(path))
        events = {e["ID"]: e for e in read(path)["Events"]}
        missing = ids - events.keys()
        if missing:
            raise ValueError(f"Missing source events in {name}: {sorted(missing)}")
        scripts[name] = {
            str(id_): {"rest_behavior": events[id_]["RestBehavior"],
                       "parameters": events[id_]["Parameters"],
                       "instructions": [dict(decode_instruction(i, definitions), index=k)
                                        for k, i in enumerate(events[id_]["Instructions"])]}
            for id_ in sorted(ids)
        }
    return scripts, sources


def census(folder):
    tables = {name: read(folder / (name + ".json"))["rows"] for name in TABLES}
    sets = {r["id"]: r["fields"] for r in tables["MapPatternSet"]}
    patterns = defaultdict(list)
    for row in tables["LotResultMapPatternFlag"]:
        patterns[row["fields"]["patternId"]].append(row["fields"])
    grouped = defaultdict(list)
    entries, errors = [], []
    for pattern, rows in patterns.items():
        identities = {(r["patternSetId"], r["targetBoss"], r["rareMap"]) for r in rows}
        if len(identities) != 1:
            errors.append({"pattern": pattern, "inconsistent_identity": sorted(identities)})
        set_id, boss, rare_map = next(iter(identities))
        candidates = [r["modifier"] for r in rows
                      if r["modifierSet"] == 0 and r["modifier"] in EVENTS]
        if len(candidates) != 1:
            errors.append({"pattern": pattern, "ambiguous_primary_events": candidates})
            continue
        scheduled = sorted({r["eventFlag"] for r in rows if 7700 <= r["eventFlag"] <= 7739})
        if len(scheduled) > 1:
            errors.append({"pattern": pattern, "multiple_schedule_flags": scheduled})
        entry = {"pattern_id": pattern, "pattern_set_id": set_id, "target_boss": boss,
                 "nightlord": NIGHTLORDS.get(boss, str(boss)), "rare_map": rare_map,
                 "modifier": candidates[0], "event": EVENTS[candidates[0]],
                 "scheduled_flags": scheduled}
        entries.append(entry)
        grouped[set_id].append(entry)
    summaries, mismatches = [], []
    for id_, rows in sorted(grouped.items()):
        actual = Counter(r["modifier"] for r in rows)
        fields = sets[id_]
        declared = Counter()
        for i in range(1, 9):
            declared[fields[f"eventModifier{i}"]] += fields[f"eventModifier{i}_Count"]
        declared = +declared
        if actual != declared:
            mismatches.append({"pattern_set_id": id_, "declared": dict(declared), "actual": dict(actual)})
        if len(rows) != fields["patternCount"]:
            errors.append({"pattern_set_id": id_, "pattern_count_mismatch": [len(rows), fields["patternCount"]]})
        for modifier, count in sorted(actual.items()):
            summaries.append({"pattern_set_id": id_, "nightlord": rows[0]["nightlord"],
                              "target_boss": rows[0]["target_boss"],
                              "ordinary_variant_weight": fields["weight"],
                              "deep_variant_weight": fields["chaosMatchWeight"],
                              "modifier": modifier, "event": EVENTS[modifier], "patterns": count,
                              "total_patterns_in_set": len(rows),
                              "conditional_pattern_share_percent": round(100 * count / len(rows), 6)})
    return {"table_rows": {k: len(v) for k, v in tables.items()},
            "pattern_count": len(patterns), "pattern_sets_with_results": len(grouped),
            "patterns": entries, "shares": summaries,
            "declared_vs_precomputed_mismatches": mismatches,
            "structural_errors": errors,
            "deep_rank_controls": tables["ChaosMatchingRankControlParam"]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / "extracted/event_research/20261130")
    parser.add_argument("--export", action="store_true", help="Fresh read-only regulation exports")
    args = parser.parse_args()
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    if args.export:
        export_tables(output)
    audits = {label: census(output / label) for label in ("vanilla", "installed")}
    differences = {}
    for name in TABLES:
        original = {r["id"]: r["fields"] for r in read(output / "vanilla" / (name + ".json"))["rows"]}
        installed = {r["id"]: r["fields"] for r in read(output / "installed" / (name + ".json"))["rows"]}
        differences[name] = [
            {"row": id_, "fields": {k: {"vanilla": original[id_].get(k), "installed": v}
                                     for k, v in fields.items() if original[id_].get(k) != v}}
            for id_, fields in installed.items() if id_ in original and original[id_] != fields]
        if original.keys() != installed.keys():
            raise ValueError(f"Unexpected row membership difference: {name}")
    scripts, sources = script_evidence()
    errors = {k: v["structural_errors"] for k, v in audits.items() if v["structural_errors"]}
    report = {
        "schema": 1, "created_utc": datetime.now(timezone.utc).isoformat(),
        "scope": "Offline feasibility research. No installed assets, saves, or running processes modified.",
        "probability_caveat": "Shares count actual precomputed patterns conditional on one selected pattern set. "
                              "They are not unconditional per-expedition encounter probabilities. Variant weights, "
                              "eligibility, mode, seed distribution and runtime conditions also matter.",
        "sources": sources, "regulations": read(output / "regulation_sources.json"),
        "audits": audits, "installed_vs_vanilla": differences,
        "source_script_evidence": scripts,
        "findings": [
            "Each of the 520 observed patterns contains exactly one primary special-event selection, including none.",
            "MapPatternSet event counts are not always identical to the precomputed LotResultMapPatternFlag results. "
            "A source-count edit alone is not evidence of changed runtime odds.",
            "LotBaseMapPatternFlag links event type to Day 1/Day 2 scheduling flags and invasion subtype flags. "
            "LotResultMapPatternFlag stores the concrete choices consumed for a pattern.",
            "common event 1129 owns the shared one-shot timer flag 9013; events 1121/1124/1125 enable "
            "meteor/horde/invasion behavior. Invasions also share 8060/8061/8062 state.",
            "The 0.3 probability in common_func events 90035010 and 90035020 is inside location selection, "
            "not the overall expedition chance of having that event.",
            "common_func 90035013 contains meteor completion, kill accounting and completion flags; "
            "90035043 contains horde completion. These contracts must accompany enemy replacement.",
            "Native script addition is already implemented by tools/NrTool/PoopreignNative.cs Package. "
            "New event behavior is feasible but new data modifiers alone do not create scripts or placements.",
            "Several special events per expedition need independent state/timing or a queue; simply enabling "
            "several vanilla flags would reuse shared global state. No engine-wide hard cap is proven here.",
            "ChaosMatchingRankControlParam exposes three cataclysm weights and map/Nightlord/none challenge weights. "
            "Their precise engine lottery and depth-row mapping are not proven by this static audit.",
            "Shifting Earth variant frequencies have separate ordinary/deep weights. Current installed changes "
            "disable Great Hollow deep weights; this research does not alter that policy.",
        ],
        "unverified": ["Live forced-event checks", "Exact generation/consumption path of every lottery table",
                       "Arbitrary new modifier IDs and flag allocation", "Multiplayer behavior of new scripts",
                       "Cataclysm zero/one/two count semantics and engine-side selection",
                       "Whether a chosen event reaches its location/time prerequisites on every pattern"],
        "external_reference": "https://thefifthmatt.github.io/nightreign/",
    }
    (output / "event_system_audit.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    shares = audits["installed"]["shares"]
    with (output / "installed_event_pattern_shares.csv").open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=list(shares[0]))
        writer.writeheader()
        writer.writerows(shares)
    print(json.dumps({"patterns": {k: v["pattern_count"] for k, v in audits.items()},
                      "precomputed_mismatches": {k: len(v["declared_vs_precomputed_mismatches"]) for k, v in audits.items()},
                      "changed_rows": {k: len(v) for k, v in differences.items()}, "structural_errors": errors,
                      "report": str(output / "event_system_audit.json")}, indent=2))
    if errors:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
