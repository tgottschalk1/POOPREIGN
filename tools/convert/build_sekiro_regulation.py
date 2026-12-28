"""Append every built Sekiro roster model's param rows onto the preserved DS1 + Chained Ogre regulation.

    tools/.venv/Scripts/python.exe tools/convert/build_sekiro_regulation.py [--install]

The base is frozen once (backups/sekiro_roster_base/regulation.bin = mod/regulation.bin before any roster row was
installed) so rebuilding is idempotent: param-append refuses to replace any existing row, and the preservation
report proves every pre-existing DS1/Ogre row is untouched. Specs come from extracted/sekiro/roster_specs/<dst>.json
(written by build_sekiro_enemy.py --install).

For a targeted existing-row fix without installing pending import specs:
    --amend-only data/poopreign/limveld_amendments.json --install
This snapshots the CURRENT combined regulation and changes only the listed fields.
Full roster rebuilds also include data/poopreign/*_amendments.json automatically.

NOTE: tools/convert/build_params.py (DS1) rebuilds from VANILLA and would drop the Ogre and roster rows; after
using it, refresh the base (--rebase) and rerun this script.
"""
import argparse
from datetime import datetime
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
TOOL = ROOT / "tools/NrTool/bin/out/NrTool.exe"
BASE = ROOT / "backups/sekiro_roster_base/regulation.bin"
SPECS = ROOT / "extracted/sekiro/roster_specs"
PROBE_CHUNK = 150  # ids per param-dump id-list probe; its own cap is 200


def vfx_category_fix(row, source):
    """Nightreign plays SpEffectVfx rows in 8 categories (0-7) and keeps one slot per category in a fixed stack array
    (RVA 0x499D40): an ELDEN RING row with playCategory 8 (its transform category) overflows it and the game fast-fails
    (stack cookie) as soon as the effect is on a character (Red Bear's Claw, 2026-11-29). Transforms -> NR's transform
    category 2, anything else -> 0."""
    vals = row.get("set") or {}
    if row.get("param") == "SpEffectVfxParam" and vals.get("playCategory", 0) >= 8:
        fixed = 2 if vals.get("transformProtectorId", -1) > 0 else 0
        print(f"SpEffectVfx {row['id']} ({source}): playCategory {vals['playCategory']} -> {fixed}")
        vals["playCategory"] = fixed


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def expected_base_npcs():
    """{NpcParam id: what it is} that a legitimate pre-roster base must contain, derived from committed data.

    base.json calls the frozen base "DS1 imports + Chained Ogre (pre-roster)". Those two groups are the only rows in
    it that NO roster spec regenerates, so losing them loses them for good:
      * the DS1 imports are rebuilt by tools/convert/build_params.py, which collects every bosses/*/*/boss.json with
        an "import" block (all 24 are under bosses/DarkSouls1);
      * the Chained Ogre is NOT in data/sekiro_roster.json and has no "import" block, so build_params.py does not
        emit it - its rows come from its own flow (build_sekiro_combat.py / build_sekiro_grabs.py against an
        extracted/sekiro/c5020 tree).
    """
    import re as _re
    wanted = {}
    for boss_file in sorted((ROOT / "bosses").glob("*/*/boss.json")):
        text = _re.sub(r"^\s*//.*$", "", boss_file.read_text(encoding="utf-8"), flags=_re.M)
        definition = json.loads(text)
        npc = (definition.get("spawn") or {}).get("npc_param")
        if not isinstance(npc, int) or npc <= 0:
            continue
        if "import" in definition:
            wanted[npc] = f"DS1 import {boss_file.parent.name}"
        elif boss_file.parent.name == "ChainedOgre":
            wanted[npc] = "Chained Ogre (own build flow, not a roster spec)"
    return wanted


def required_amend_targets():
    """{(param, id): source file} for every row this builder will later amend in place.

    `param-append` refuses to amend a row that does not exist, so an `amend_existing` row in any amendment file is a
    hard requirement on the frozen base. The Chained Ogre's ThrowParam 11502000 is the one that made a DS1-only base
    useless; this finds any other, from the same files main() actually applies."""
    wanted = {}
    sources = (sorted((ROOT / "bosses/Sekiro").glob("*/regulation_amendments.json"))
               + sorted((ROOT / "data/poopreign").glob("*_amendments.json")))
    for path in sources:
        for row in json.loads(path.read_text())["rows"]:
            if row.get("amend_existing"):
                wanted[(row["param"], row["id"])] = str(path.relative_to(ROOT))
    return wanted


def amend_targets_present(candidate, wanted):
    """Which required amend targets a candidate regulation actually has."""
    missing = {}
    env = {**os.environ, "MSYS_NO_PATHCONV": "1"}
    for param in sorted({p for p, _ in wanted}):
        ids = sorted({i for p, i in wanted if p == param})
        pattern = "^(" + "|".join(str(i) for i in ids) + ")$"
        result = subprocess.run([str(TOOL), "param-dump", param, "0", pattern, str(Path(candidate).resolve())],
                                cwd=ROOT, env=env, capture_output=True, text=True)
        if result.returncode:
            raise RuntimeError(f"could not read {param} from {candidate}: {(result.stdout + result.stderr)[-400:]}")
        found = {int(tok) for tok in result.stdout.split() if tok.isdigit()}
        for i in ids:
            if i not in found:
                missing[(param, i)] = wanted[(param, i)]
    return missing


def base_contents(candidate):
    """({present}, {missing}) of expected_base_npcs() inside a candidate regulation, via NrTool param-dump."""
    wanted = expected_base_npcs()
    if not wanted:
        return {}, {}
    pattern = "^(" + "|".join(str(i) for i in sorted(wanted)) + ")$"
    result = subprocess.run([str(TOOL), "param-dump", "NpcParam", "0", pattern, str(Path(candidate).resolve())],
                            cwd=ROOT, env={**os.environ, "MSYS_NO_PATHCONV": "1"}, capture_output=True, text=True)
    if result.returncode:
        raise RuntimeError(f"could not read {candidate}: {(result.stdout + result.stderr)[-500:]}")
    found = {int(tok) for tok in result.stdout.split() if tok.isdigit()}
    return ({i: w for i, w in wanted.items() if i in found},
            {i: w for i, w in wanted.items() if i not in found})


def collect_rows(amend_only=None, append_only=None, append_lot_variations=False):
    """(rows, {(param, id): (source, row)}) that a build with these options would write, in the order it writes them.

    Factored out of main() so the freeze guard can ask the same question main() answers: which rows does a full
    roster build APPEND? Behaviour is unchanged - the callers below are the only difference."""
    targeted = amend_only or append_only
    rows, seen = [], {}
    for spec in ([Path(append_only)] if append_only else [] if targeted else sorted(SPECS.glob("c*.json"))):
        for row in json.loads(spec.read_text())["rows"]:
            vfx_category_fix(row, spec.name)
            if append_only and (row.get("amend_existing") or row.get("allow_existing")):
                if not (append_lot_variations and row.get("amend_existing") and not row.get("allow_existing")
                        and row["param"] == "LotResultSmallBaseAndSpot" and set(row.get("set", {})) == {"variationId"}):
                    raise ValueError("append-only accepts new rows and explicitly scoped native variation amendments")
            key = (row["param"], row["id"])
            if key in seen:
                if row != seen[key][1]:
                    if key[0] != "Bullet":
                        raise ValueError(f"{key} defined differently by {seen[key][0]} and {spec.name}")
                    # Phase models share source bullets; only their converted visual ids differ. First model wins.
                    print(f"WARNING {key}: {spec.name} visual differs from {seen[key][0]}; keeping the first")
                continue
            seen[key] = (spec.name, row)
            rows.append(row)
    # POOPREIGN rows (tools/poopreign/gen_levels.py: level keyframes past 15), committed with the gamemode data
    poop = ROOT / "data/poopreign/regulation_rows.json"
    for row in (json.loads(poop.read_text())["rows"] if poop.exists() and not targeted else []):
        key = (row["param"], row["id"])
        if key in seen:
            raise ValueError(f"{key} defined by {seen[key][0]} and POOPREIGN")
        seen[key] = ("poopreign", row)
        rows.append(row)
    # Boss Lab test-arena warp triggers (data/lab_regulation_rows.json, tools/lab/install_lab_warps.py)
    lab = ROOT / "data/lab_regulation_rows.json"
    for row in (json.loads(lab.read_text())["rows"] if lab.exists() and not targeted and not append_only else []):
        key = (row["param"], row["id"])
        if key in seen:
            raise ValueError(f"{key} defined by {seen[key][0]} and the Boss Lab rows")
        seen[key] = ("lab", row)
        rows.append(row)
    # Reviewed hand-written corrections (e.g. Chained Ogre stance-break criticals) are committed with the boss.
    amendments = ([Path(amend_only)] if amend_only else [] if append_only else
                  sorted((ROOT / "bosses/Sekiro").glob("*/regulation_amendments.json")) +
                  sorted((ROOT / "data/poopreign").glob("*_amendments.json")))
    for amendment in amendments:
        for row in json.loads(amendment.read_text())["rows"]:
            if amend_only and not row.get("amend_existing"):
                raise ValueError("amend-only accepts explicit existing-row field amendments only")
            key = (row["param"], row["id"])
            if key in seen:
                raise ValueError(f"{key} amended twice ({amendment})")
            seen[key] = (amendment.parent.name, row)
            rows.append(row)
    return rows, seen


def roster_rows_present(candidate, rows):
    """{param: [ids]} of rows a full build APPENDS that the candidate regulation ALREADY contains.

    The other two freeze checks only ask whether the pre-roster rows are PRESENT, which the combined regulation also
    satisfies - so `--rebase` run after any roster build froze the combined build as the base, and every later build
    then died in NrParams.Build ("Append may not replace any existing row"). An empty result is the only acceptable
    candidate: a pre-roster base by definition has none of these ids. `amend_existing` / `allow_existing` rows are
    excluded - those are required to exist (required_amend_targets covers them).

    Probes in chunks because `param-dump` id-list mode truncates at 200 ids; a chunk can never exceed that, and
    NrTool now reports truncation on stderr rather than letting it read as "absent"."""
    wanted = {}
    for row in rows:
        if row.get("amend_existing") or row.get("allow_existing"):
            continue
        wanted.setdefault(row["param"], set()).add(row["id"])
    env = {**os.environ, "MSYS_NO_PATHCONV": "1"}
    found = {}
    for param, ids in sorted(wanted.items()):
        ordered = sorted(ids)
        for i in range(0, len(ordered), PROBE_CHUNK):
            chunk = ordered[i:i + PROBE_CHUNK]
            pattern = "^(" + "|".join(str(x) for x in chunk) + ")$"
            result = subprocess.run([str(TOOL), "param-dump", param, "0", pattern, str(Path(candidate).resolve())],
                                    cwd=ROOT, env=env, capture_output=True, text=True)
            if result.returncode:
                raise RuntimeError(f"could not read {param} from {candidate}: {(result.stdout + result.stderr)[-400:]}")
            if "truncated at" in result.stderr:
                raise RuntimeError(f"param-dump truncated its {param} answer; the probe cannot prove absence: "
                                   f"{result.stderr.strip()[-200:]}")
            hit = {int(tok) for tok in result.stdout.split() if tok.isdigit()} & set(chunk)
            if hit:
                found.setdefault(param, set()).update(hit)
    return {p: sorted(v) for p, v in sorted(found.items())}


def main(install, rebase, amend_only=None, append_only=None, freeze_allow_missing=False, base_regulation=None,
         append_lot_variations=False):
    if base_regulation is not None and (install or not append_only or rebase or amend_only):
        raise ValueError("An explicit preserved base is only valid for staging an append-only build")
    if install and "nightreign.exe" in subprocess.check_output(
            ["tasklist", "/FI", "IMAGENAME eq nightreign.exe", "/FO", "CSV"], text=True).lower():
        raise RuntimeError("Nightreign is running: use staging without --install; no installed files were changed")
    if install and (ROOT/"extracted/poopreign/native_owned.json").exists():
        raise RuntimeError("Uninstall the owned native encounter package with tools/poopreign/native_encounters.py --uninstall before replacing its regulation; reinstall the package afterwards")
    targeted = amend_only or append_only
    if (targeted and rebase) or (amend_only and append_only):
        raise ValueError("targeted modes are exclusive and may not rebase the preserved roster")
    installed = ROOT / "mod/regulation.bin"
    if not targeted and (rebase or not BASE.exists()):
        if not installed.exists():
            # Clean checkout: there is nothing to freeze. The base is "mod/regulation.bin before any roster row",
            # i.e. the output of the FIRST build - not the game's own regulation, and not something to invent here.
            raise RuntimeError(
                f"{installed.relative_to(ROOT)} does not exist, so there is no pre-roster regulation to freeze as "
                f"{BASE.relative_to(ROOT)}.\nThis is a first build on this machine. The base must be reconstructed "
                "before any roster rows are appended - see docs/DS2_CLEAN_CHECKOUT_RECOVERY.md for the ordered "
                "steps and what the base must contain. Building only the DS1 rows is NOT sufficient: the Chained "
                "Ogre's rows come from its own flow and no roster spec regenerates them.")
        # A candidate that ALREADY contains roster-append rows is a combined regulation, not a pre-roster base.
        # Checked before the presence checks and never bypassable: --freeze-allow-missing records a knowingly
        # partial base, it must not be able to record a poisoned one.
        poisoned = roster_rows_present(installed, collect_rows()[0])
        if poisoned:
            total = sum(len(v) for v in poisoned.values())
            lines = "\n".join(f"    {p}: {len(v)} row(s) already present, e.g. {v[:6]}"
                              for p, v in poisoned.items())
            raise RuntimeError(
                f"refusing to freeze {BASE.relative_to(ROOT)}: {installed.relative_to(ROOT)} already contains "
                f"{total} of the rows a roster build appends, so it is a COMBINED regulation, not the pre-roster "
                f"base:\n{lines}\n"
                "Freezing it would make every later build fail in param-append ('Append may not replace any "
                "existing row'). Rebuild the pre-roster regulation first (tools/convert/build_params.py for the "
                "DS1 rows plus the Chained Ogre's own flow - docs/DS2_CLEAN_CHECKOUT_RECOVERY.md), then --rebase. "
                f"The existing base at {BASE.relative_to(ROOT)} has NOT been touched.")
        present, missing = base_contents(installed)
        amend_wanted = required_amend_targets()
        amend_missing = amend_targets_present(installed, amend_wanted)
        if (missing or amend_missing) and not freeze_allow_missing:
            lines = "\n".join(f"    NpcParam {i}: {w}" for i, w in sorted(missing.items()))
            lines += "\n" + "\n".join(f"    {p} {i}: amended by {w}, so it must already exist"
                                      for (p, i), w in sorted(amend_missing.items()))
            raise RuntimeError(
                f"refusing to freeze {BASE.relative_to(ROOT)}: {installed.relative_to(ROOT)} is missing "
                f"{len(missing)} of the {len(present) + len(missing)} pre-roster NpcParam rows and "
                f"{len(amend_missing)} of the {len(amend_wanted)} rows a later amendment will edit in place; "
                f"nothing else regenerates them:\n{lines.strip()}\n"
                "Build them first (docs/DS2_CLEAN_CHECKOUT_RECOVERY.md), or pass --freeze-allow-missing to record a "
                "deliberately partial base in base.json.")
        BASE.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(installed, BASE)
        (BASE.parent / "base.json").write_text(json.dumps(
            {"sha256": digest(BASE), "frozen": datetime.now().isoformat(),
             "contents": "DS1 imports + Chained Ogre (pre-roster)",
             "verified_npc_rows": {str(i): w for i, w in sorted(present.items())},
             "missing_npc_rows": {str(i): w for i, w in sorted(missing.items())},
             "verified_amend_targets": sorted(f"{p} {i}" for p, i in amend_wanted if (p, i) not in amend_missing),
             "missing_amend_targets": sorted(f"{p} {i}" for p, i in amend_missing)}, indent=2))
        print(f"froze base {digest(BASE)} ({len(present)} expected NpcParam rows, "
              f"{len(amend_wanted) - len(amend_missing)}/{len(amend_wanted)} amend targets present"
              + (f", {len(missing) + len(amend_missing)} MISSING" if missing or amend_missing else "") + ")")
    if targeted and not installed.exists():
        raise RuntimeError(f"targeted modes amend the installed combined regulation, but "
                           f"{installed.relative_to(ROOT)} does not exist; run a full build first")
    work = ROOT / "extracted/sekiro/build" / f"regulation-{datetime.now():%Y%m%d-%H%M%S}"
    work.mkdir(parents=True)
    # None = nothing installed yet (first install); otherwise the hash the install step must still see.
    install_before = digest(installed) if installed.exists() else None
    input_base = BASE
    if targeted:
        # Targeted POOPREIGN map fix: preserve the CURRENT combined package,
        # without installing unrelated pending import specifications.
        input_base = work / "input_regulation.bin"
        shutil.copy2(Path(base_regulation) if base_regulation is not None else ROOT / "mod/regulation.bin", input_base)
    rows, seen = collect_rows(amend_only, append_only, append_lot_variations)
    if not rows:
        raise ValueError("no roster specs built yet")
    if not targeted:
        # Central normalization always starts from authored specs and the frozen
        # base, so repeated builds cannot compound previously installed scaling.
        sys.path.insert(0, str(ROOT / "tools"))
        from scaling.build import generate, table
        from scaling.matches import COMBAT_TABLES
        base_dump = ROOT / "extracted/scaling/frozen_base_npcs.json"
        stamp = base_dump.with_suffix(".sha256")
        base_digest = digest(BASE)
        combat_dumps = {name: base_dump.with_name(f"frozen_{name}.json") for name in COMBAT_TABLES}
        if not stamp.exists() or stamp.read_text() != base_digest or any(
                not path.exists() for path in (base_dump, *combat_dumps.values())):
            base_dump.parent.mkdir(parents=True, exist_ok=True)
            for name, path in {"NpcParam": base_dump, **combat_dumps}.items():
                subprocess.run([str(TOOL), "param-json", name, str(path)], cwd=ROOT / "tools/smithbox",
                               env={**os.environ, "NR_REGULATION": str(BASE)}, check=True)
            stamp.write_text(base_digest)
        base_npcs = {r["id"]: r["fields"] for r in json.loads(base_dump.read_text())["rows"]}
        # Native source templates not present in the early frozen base remain
        # readable in the owner's extracted current regulation snapshot.
        native = json.loads((ROOT / "extracted/nightreign/params/NpcParam.json").read_text())["rows"]
        base_npcs = {**{r["id"]: r["fields"] for r in native}, **base_npcs}
        rows, runtime = generate(rows, base_npcs, {name: table(path) for name, path in combat_dumps.items()})
        (work / "scaling_runtime.json").write_text(json.dumps(runtime, indent=1) + "\n")
    # This is a persistent project policy, not a one-off installed-row patch:
    # full, append-only and targeted builds all filter ally hits and normalize
    # hostile factions, including newly imported projectiles and phase bodies.
    sys.path.insert(0, str(ROOT / "tools/poopreign"))
    from combat_policy import apply_to_build
    rows = apply_to_build(rows, input_base, work, TOOL, ROOT)
    (work / "spec.json").write_text(json.dumps({"rows": rows}, indent=1))
    env = {**os.environ, "MSYS_NO_PATHCONV": "1"}
    for args in (["param-check", work / "spec.json"],
                 ["param-append", work / "spec.json", input_base, work / "regulation.bin", work / "preservation.json"]):
        result = subprocess.run([str(TOOL), *map(str, args)], cwd=ROOT, env=env, capture_output=True, text=True)
        (work / f"{args[0]}.log").write_text(result.stdout + result.stderr)
        if result.returncode:
            raise RuntimeError(f"{args[0]} failed: {(result.stdout + result.stderr)[-2000:]}")
    print(f"{len(rows)} {'field amendments' if amend_only else 'roster rows'} -> {work / 'regulation.bin'}")
    if install:
        if "nightreign.exe" in subprocess.check_output(["tasklist", "/FI", "IMAGENAME eq nightreign.exe", "/FO", "CSV"], text=True).lower():
            raise RuntimeError("Close Nightreign before installing the regulation (staged: " + str(work / "regulation.bin") + ")")
        target = ROOT / "mod/regulation.bin"
        if (digest(target) if target.exists() else None) != install_before:
            raise RuntimeError("Combined regulation changed during conversion; install deferred")
        if target.exists():
            shutil.copy2(target, work / "previous_regulation.bin")
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(work / "regulation.bin", target)
        if (work / "scaling_runtime.json").exists():
            shutil.copy2(work / "scaling_runtime.json", ROOT / "data/scaling_runtime.json")
        if digest(target) != digest(work / "regulation.bin"):
            raise RuntimeError("regulation install hash mismatch")
        print("installed", target)
        # POOPREIGN finds its tables in memory by row-id fingerprints of the regulation the game loads: refresh them
        subprocess.run([sys.executable, str(ROOT / "tools/poopreign/gen_params.py")], cwd=ROOT, check=True)
        subprocess.run([sys.executable, str(ROOT / "tools/poopreign/index_installed_content.py")], cwd=ROOT, check=True)
    return work


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--install", action="store_true")
    p.add_argument("--rebase", action="store_true", help="refreeze the base from the current mod/regulation.bin")
    p.add_argument("--amend-only", help="apply only an explicit existing-row amendment file to the current combined regulation")
    p.add_argument("--append-only", help="append only new rows from this specification to the current combined regulation")
    p.add_argument("--freeze-allow-missing", action="store_true",
                   help="freeze a base that is knowingly missing expected pre-roster rows (records them in base.json)")
    a = p.parse_args()
    main(a.install, a.rebase, a.amend_only, a.append_only, a.freeze_allow_missing)
