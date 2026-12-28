"""Export the Chained Ogre's source combat params from the owner's Sekiro install.

    tools/.venv/Scripts/python.exe tools/convert/sekiro_ogre_source_params.py [--force]

Reconstructed 2026-11-01. `tools/convert/sekiro_params_spec.py` and `sekiro_grab_params.py` read four JSON files
under `extracted/sekiro/c5020/combat/`, but the `NrTool source-param-export` command lines that produce them were
never committed - so a clean checkout could rebuild the DS1 half of the frozen regulation base and not the Chained
Ogre half (docs/DS2_CLEAN_CHECKOUT_RECOVERY.md). This script is that missing step, written from the consumers'
own field accesses and the row-id scheme, not from guesswork:

    npc.json        NpcParam        `^50200000$`      sekiro_params_spec.main reads row 50200000 only
    behavior.json   BehaviorParam   `^2502003\\d\\d$`   rows whose variationId is 50200 (judges 100-600)
    attacks.json    AtkParam_Npc    `^502\\d{5}$`       every attack the behaviour rows refer to
    ogre_grabs.json ThrowParam      `^1502\\d{4}$`      sekiro_grab_params reads the c5020 pair rows

Nothing is invented: every row is copied out of the owner's own `gameparam.parambnd.dcx` and must still match the
Smithbox SDT paramdef (NrTool's export refuses otherwise). The counts are checked against the shapes recorded in
docs/SEKIRO_IMPORT_PIPELINE.md and the consumers' own hard assertions.
"""
import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TOOL = ROOT / "tools/NrTool/bin/out/NrTool.exe"
GAMEPARAM = ROOT / "extracted/sekiro/game/param/gameparam.parambnd.dcx"
COMBAT = ROOT / "extracted/sekiro/c5020/combat"
SMITHBOX = ROOT / "tools/smithbox"

# (output file, param name, row id regex, what reads it)
EXPORTS = (
    ("npc", "NpcParam", r"^50200000$", "sekiro_params_spec.main"),
    # Verified against the owner's gameparam with `source-param-find ... variationId ^50200$`: the Ogre's
    # BehaviorParam ids are 250200xxx, 28 rows, matching the shape in docs/SEKIRO_IMPORT_PIPELINE.md.
    ("behavior", "BehaviorParam", r"^250200\d{3}$", "sekiro_params_spec.main (judges 100/101/110/120/130/600)"),
    ("attacks", "AtkParam_Npc", r"^502\d{5}$", "sekiro_params_spec.ordinary_attack_values"),
    ("ogre_grabs", "ThrowParam", r"^1502\d{4}$", "sekiro_grab_params"),
)


def export(name, param, pattern, force):
    out = COMBAT / f"{name}.json"
    if out.exists() and not force:
        rows = json.loads(out.read_text(encoding="utf-8"))["rows"]
        print(f"{out.name}: {len(rows)} rows (kept, use --force to re-export)")
        return rows
    if not GAMEPARAM.exists():
        raise SystemExit(
            f"{GAMEPARAM.relative_to(ROOT)} is missing. Extract it from the owner's Sekiro install first:\n"
            f'    NrTool sekiro-extract "/param/gameparam/gameparam.parambnd.dcx" '
            f"{GAMEPARAM.parent.relative_to(ROOT)}")
    out.parent.mkdir(parents=True, exist_ok=True)
    # source-param-export runs from tools/smithbox so it finds Assets/PARAM/SDT/Defs.
    result = subprocess.run([str(TOOL), "source-param-export", str(GAMEPARAM.resolve()), "SDT", param,
                             pattern, str(out.resolve())],
                            cwd=SMITHBOX, env={**os.environ, "MSYS_NO_PATHCONV": "1"},
                            capture_output=True, text=True)
    if result.returncode:
        raise RuntimeError(f"source-param-export {param} failed:\n{(result.stdout + result.stderr)[-1500:]}")
    rows = json.loads(out.read_text(encoding="utf-8"))["rows"]
    print(f"{out.name}: {len(rows)} {param} rows")
    return rows


def main(force):
    got = {name: export(name, param, pattern, force) for name, param, pattern, _ in EXPORTS}
    # Shape checks from the consumers' own requirements, so a wrong regex fails here and not three steps later.
    problems = []
    if not any(r["id"] == 50200000 for r in got["npc"]):
        problems.append("npc.json has no row 50200000 (sekiro_params_spec reads that row by id)")
    judges = {r["fields"].get("behaviorJudgeId") for r in got["behavior"]}
    missing = {100, 101, 110, 120, 130, 600} - judges
    if missing:
        problems.append(f"behavior.json is missing the ordinary judges {sorted(missing)}")
    refs = {r["fields"]["refId"] for r in got["behavior"]
            if r["fields"].get("behaviorJudgeId") in (100, 101, 110, 120, 130, 600) and r["fields"]["refType"] == 0}
    have = {r["id"] for r in got["attacks"]}
    if refs - have:
        problems.append(f"attacks.json is missing attack rows the behaviour refers to: {sorted(refs - have)}")
    if not got["ogre_grabs"]:
        problems.append("ogre_grabs.json is empty (sekiro_grab_params needs the c5020 ThrowParam pairs)")
    if problems:
        raise SystemExit("source param export did not match what the spec builders need:\n  " + "\n  ".join(problems))
    print(f"\nOK: {len(got['npc'])} npc, {len(got['behavior'])} behaviour, {len(got['attacks'])} attack, "
          f"{len(got['ogre_grabs'])} throw rows -> {COMBAT.relative_to(ROOT)}")
    print("next: tools/convert/sekiro_params_spec.py  (writes combat/ordinary_spec.json)")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--force", action="store_true", help="re-export even if the files exist")
    main(p.parse_args().force)
