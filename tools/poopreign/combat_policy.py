"""Shared no-enemy-friendly-fire policy, applied to every regulation build.

NPC attacks cannot hit allies; projectile ally-hit bypasses are disabled. All
hostile NPC factions use the same enemy faction, including helpers and phases.
Player attack tables, attack damage and friendly/neutral NPC factions are kept.
"""
from copy import deepcopy
from datetime import datetime
import hashlib
import json
import os
from pathlib import Path
import subprocess
import shutil

from placement_roles import COMBAT_TEAMS

ENEMY_TEAM = 6
TABLES = ("NpcParam", "AtkParam_Npc", "Bullet")


def required_fields(param, fields):
    if param == "NpcParam":
        return {"teamType": ENEMY_TEAM} if fields.get("teamType") in COMBAT_TEAMS else {}
    if param == "AtkParam_Npc":
        return {"friendlyTarget": 0}
    if param == "Bullet":
        return {"isHitBothTeam": 0}
    return {}


def enforce(rows, tables):
    """Pure/idempotent. Merge authored rows with policy-only base amendments."""
    result = deepcopy(rows)
    by_key = {(r["param"], r["id"]): r for r in result}
    resolved = {}

    def fields(param, id_, chain=()):
        key = param, id_
        if key in resolved:
            return resolved[key]
        if key in chain:
            raise ValueError("Cyclic combat-policy param inheritance: " + str(key))
        row = by_key.get(key)
        base = deepcopy(tables.get(param, {}).get(id_, {}))
        if row:
            if "copy_from" in row:
                base = deepcopy(fields(param, row["copy_from"], (*chain, key)))
            base.update(row.get("set", {}))
        resolved[key] = base
        return base

    for param in TABLES:
        ids = sorted(set(tables.get(param, {})) | {id_ for table, id_ in by_key if table == param})
        for id_ in ids:
            effective = fields(param, id_)
            changes = {k: v for k, v in required_fields(param, effective).items() if effective.get(k) != v}
            if not changes:
                continue
            row = by_key.get((param, id_))
            if row is None:
                row = dict(param=param, id=id_, amend_existing=True,
                           name="Shared enemy no-friendly-fire policy", set={})
                result.append(row)
                by_key[param, id_] = row
            row.setdefault("set", {}).update(changes)
    return result


def apply_to_build(rows, regulation, work, tool, root):
    """Inspect the build's frozen input, never a concurrently changing install."""
    tables = {}
    for param in TABLES:
        path = Path(work) / ("combat_policy_" + param + ".json")
        subprocess.run([str(tool), "param-json", param, str(path)],
                       cwd=Path(root)/"tools/smithbox",
                       env={**os.environ, "NR_REGULATION": str(regulation)},
                       capture_output=True, text=True, check=True)
        data = json.loads(path.read_text(encoding="utf-8-sig"))
        tables[param] = {r["id"]: r["fields"] for r in data["rows"]}
        expected = {"NpcParam": "teamType", "AtkParam_Npc": "friendlyTarget", "Bullet": "isHitBothTeam"}[param]
        if not tables[param] or any(expected not in fields for fields in tables[param].values()):
            raise ValueError("Cannot enforce enemy hit policy: empty/incompatible " + param + " dump")
    result = enforce(rows, tables)
    Path(work, "combat_policy_receipt.json").write_text(json.dumps(dict(
        enemy_team=ENEMY_TEAM, friendly_npc_hits=False, both_team_projectiles=False,
        appended_policy_amendments=len(result)-len(rows)), indent=2)+"\n", encoding="utf8")
    return result


def stage(root):
    """Build and verify an isolated patch; never write mod/, bin/ or source data.

    The snapshot is deliberate: another importer may replace the live combined
    regulation while the owner is playing. Install later through the shared
    builder, which applies the policy afresh to that day's combined regulation.
    """
    root = Path(root).resolve()
    work = root / "extracted/combat_policy" / datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    work.mkdir(parents=True)
    source, snapshot = root / "mod/regulation.bin", work / "input_regulation.bin"
    digest = lambda path: hashlib.sha256(path.read_bytes()).hexdigest()
    before = digest(source)
    shutil.copy2(source, snapshot)
    if digest(snapshot) != before or digest(source) != before:
        raise RuntimeError("Combined regulation changed while taking the snapshot; retry staging")
    tool = root / "tools/NrTool/bin/out/NrTool.exe"
    rows = apply_to_build([], snapshot, work, tool, root)
    spec = work / "amendments.json"
    spec.write_text(json.dumps(dict(rows=rows), indent=1) + "\n", encoding="utf8")
    output = work / "regulation.bin"
    for args in (("param-check", spec),
                 ("param-append", spec, snapshot, output, work / "preservation.json")):
        result = subprocess.run([str(tool), *map(str, args)], cwd=root,
                                capture_output=True, text=True)
        (work / (args[0] + ".log")).write_text(result.stdout + result.stderr, encoding="utf8")
        if result.returncode:
            raise RuntimeError(result.stdout[-2000:] + result.stderr[-2000:])
    # Read back the actual binary rather than trusting only the input spec.
    (work / "verified").mkdir()
    remaining = apply_to_build([], output, work / "verified", tool, root)
    if remaining:
        raise RuntimeError("No-friendly-fire readback failed: policy violations remain")
    receipt = dict(input_sha256=before, output_sha256=digest(output), installed=False,
                   changes={table: sum(row["param"] == table for row in rows) for table in TABLES},
                   binary_readback_verified=True,
                   install_command=("tools/.venv/Scripts/python.exe tools/convert/build_sekiro_regulation.py --amend-only "
                                   + str(spec.relative_to(root)).replace("\\", "/") + " --install") if rows else None,
                   note=("Wait until Nightreign is closed. Shared builder reapplies policy to current combined regulation; do not copy the staged binary over later imports."
                         if rows else "Current disk snapshot already satisfies the policy; no installation needed for this snapshot. A running game's loaded regulation is not verified."))
    (work / "receipt.json").write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf8")
    print(json.dumps(dict(directory=str(work), **receipt), indent=2))
    return work


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stage", action="store_true", required=True,
                        help="Build/read back an extracted-only snapshot; never install")
    parser.parse_args()
    stage(Path(__file__).resolve().parents[2])
