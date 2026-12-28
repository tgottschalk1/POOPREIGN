"""Export vanilla matchups and the installed expedition test locations."""
import argparse
import csv
import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runtime", type=Path, default=ROOT / "data/scaling_runtime.json")
    args = parser.parse_args()
    runtime = read(args.runtime)
    manifest = read(ROOT / "data/poopreign/native_manifest.json")
    aliases = {x["ID"]: x["Name"] for x in read(ROOT / "tools/smithbox/Assets/Aliases/NR/MapNames.json")}
    arenas = {f"hk.{a['boss_key']}": a["name"]
              for path in (ROOT / "data/arenas").glob("hollow_knight_*.json") if (a := read(path))}
    tests = {e["members"][0]["registry"]: e for e in manifest["encounters"]
             if e.get("selection_system") == "spawn_test"}
    path = ROOT / "docs/Nightreign_Vanilla_Scaling.csv"
    with path.open("w", encoding="utf-8-sig", newline="") as out:
        writer = csv.writer(out)
        writer.writerow(["Registry ID", "Character", "Status", "Scaling applied", "Vanilla attack match",
                         "Vanilla NPC row", "Vanilla health match", "Fight phases", "Target actor HP",
                         "Target fight HP", "Vanilla raw attack target", "Authored raw attack sample",
                         "Attack multiplier", "Hits in Automaton sample", "Match rationale",
                         "Test map or piece", "Test map ID", "Test spawn slot", "Test X", "Test Y", "Test Z",
                         "HP policy", "Tier", "Source progression p", "HP anchor", "Old HP", "New HP", "New / old HP",
                         "Review >2x change", "Progression area", "Progression evidence", "Native poise donor", "Native poise",
                         "Fight split basis", "Missing source bodies"])
        for id_, row in sorted(runtime["matchups"].items()):
            phase = row.get("phase", {})
            test = tests.get(id_, {})
            map_id = test.get("map", "")
            name = row["display_name"]
            fm = row.get("formula", {})
            evidence = fm.get("progression", {})
            if name == id_:
                name = arenas.get(id_, id_.split(".", 1)[-1].replace("_", " ").title())
            writer.writerow([
                id_, name, row["status"], "Yes" if row["applied"] else "Pending import",
                row["reference_name"], row["npc"], phase.get("health_reference", row["reference_name"]),
                phase.get("phases", ""), row["target_hp"], round(phase["fight_hp"], 2) if phase else "",
                row["native_damage"], row.get("source_damage"), row.get("attack_multiplier"),
                row.get("calibrated_hits") if id_.startswith("hd2.") else "", row["traits"],
                aliases.get(map_id, ""), map_id, test.get("slot", ""), *(
                    [round(x, 2) for x in test["members"][0]["position"]] if test else ["", "", ""]),
                fm.get("policy", "legacy"), fm.get("tier", ""), fm.get("p", ""), fm.get("anchor", ""),
                fm.get("old_hp", ""), row["target_hp"], fm.get("ratio", ""), "REVIEW" if fm.get("review") else "",
                evidence.get("area", ""), evidence.get("urls", ""), fm.get("poise_donor", ""),
                fm.get("poise", {}).get("superArmorDurability", ""), fm.get("split_basis", ""),
                " ".join(fm.get("missing_members", [])),
            ])
    print(f"{len(runtime['matchups'])} matchups and {len(tests)} expedition locations -> {path}")


if __name__ == "__main__":
    main()
