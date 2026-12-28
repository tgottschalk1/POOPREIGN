"""Repair isolated ER fields through the combined regulation builder.

Preserve the exact selected native POOPREIGN package around the amendment;
never rebuild selection, replace another roster's rows or install staged RoR2.
"""
import argparse
import copy
from datetime import datetime
import hashlib
import json
from pathlib import Path
import shutil
import sys

from archive import regulation
from install_bosslab import closed
from param_codec import Table, schema_for
from repair_binder_layout import atomic
from soulstruct.containers import Binder
from source_data import SourceParams

ROOT = Path(__file__).resolve().parents[2]
WORK = ROOT / "extracted/eldenring/full_repair"
OUT = ROOT / "extracted/eldenring/integration"


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write(path, data):
    atomic(path, (json.dumps(data, indent=2) + "\n").encode())


def tables(folder, names=("NpcParam", "NpcThinkParam")):
    binder = Binder.from_bytes(regulation(folder, "NR"))
    return {e.stem: Table(e.get_uncompressed_data(), schema_for(ROOT, "NR", e.stem, int(binder.signature)))
            for e in binder.entries if e.stem in names}


def plan():
    native = read(OUT / "native_package.json")
    identities = read(ROOT / "content/eldenring/runtime_ids.json")
    source = SourceParams((ROOT / "extracted/eldenring/inspection/regulation.parambnd.dcx").read_bytes(), ROOT)
    installed = tables(ROOT / "mod")
    rows, expected = [], []
    for name, mapping in (("NpcThinkParam", native["think_map"]), ("NpcParam", native["npc_map"])):
        table = installed[name]
        for old, new in mapping.items():
            original = source.fields(name, int(old))
            current = table.schema.decode(table.rows[new])
            if name == "NpcThinkParam":
                desired = dict(logicId=identities["logic_goals"].get(str(original["logicId"]), original["logicId"]))
            else:
                desired = {field: original[field] for field in ("chrHitRadius", "chrHitHeight")}
            changes = {key: value for key, value in desired.items() if current[key] != value}
            if changes:
                rows.append(dict(param=name, id=new, amend_existing=True, set=changes))
                expected.append(dict(param=name, id=new, set={key: current[key] for key in changes}))
    return dict(rows=rows, expected=expected, input_regulation_sha256=digest(ROOT / "mod/regulation.bin"))


def main(install=False, spec_override=None):
    closed()
    WORK.mkdir(parents=True, exist_ok=True)
    spec = read(Path(spec_override)) if spec_override else plan()
    new_rows = [r for r in spec["rows"] if not r.get("amend_existing")]
    amended_rows = [r for r in spec["rows"] if r.get("amend_existing")]
    write(WORK / "param_amendments.json", dict(spec, rows=amended_rows))
    write(WORK / "param_additions.json", dict(spec, rows=new_rows))
    if not spec["rows"]:
        print("Isolated ER logic and collision fields already match the original source mappings")
        return
    sys.path.insert(0, str(ROOT / "tools/convert"))
    sys.path.insert(0, str(ROOT / "tools/poopreign"))
    import build_sekiro_regulation as builder
    import native_encounters as native
    if not install:
        if new_rows:
            output = builder.main(False, False, append_only=WORK / "param_additions.json")
        if amended_rows:
            output = builder.main(False, False, amend_only=WORK / "param_amendments.json")
        print(f"Staged {len(spec['rows'])} isolated ER row amendments: {output}")
        return
    backup = WORK / ("params-" + datetime.now().strftime("%Y%m%d-%H%M%S"))
    backup.mkdir()
    package, original_plan = None, None
    if native.OWNED.exists():
        manifest = read(native.MANIFEST)
        package = ROOT / "extracted/poopreign/native_package" / str(manifest["seed"])
        original_plan = read(package / "plan.json")
        if original_plan["seed"] != manifest["seed"] or original_plan["night"] != manifest["night"]:
            raise RuntimeError("Cached native selection differs from installation")
        for relative, expected in manifest["package_files"].items():
            if digest(ROOT / relative) != expected or digest(package / relative) != expected:
                raise RuntimeError("Native cached/installed content changed: " + relative)
        for name in ("plan.json", "preservation.json", "mod/regulation.bin"):
            dest = backup / "native_cache" / name
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(package / name, dest)
        journal = read(native.OWNED)
        base = Path(next(f for f in journal["files"] if f["path"] == "mod/regulation.bin")["backup"])
        shutil.copy2(base, backup / "original_native_base.bin")
        write(backup / "native_owned.json", journal)
    shutil.copy2(ROOT / "mod/regulation.bin", backup / "installed_regulation.bin")
    tracked = [ROOT / "extracted/sekiro/roster_specs/cEldenRing.json", OUT / "native_delta.json",
               OUT / "bosslab_install.json"]
    tracked.extend(path for path in (OUT / 'native_package.json',OUT / 'regulation_spec.json') if path.exists())
    for path in tracked:
        shutil.copy2(path, backup / path.name)
    receipt = dict(state="preparing", rows=spec["rows"], before=spec["input_regulation_sha256"],
                   backup=str(backup), game_launched=False, native_seed=original_plan["seed"] if package else None)

    def record():
        write(backup / "receipt.json", receipt)

    record()
    try:
        closed()
        if digest(ROOT / "mod/regulation.bin") != spec["input_regulation_sha256"]:
            raise RuntimeError("Regulation changed after amendment planning")
        if package:
            native.uninstall()
        # Prove that the preserved pre-native base has every owned ER row and
        # the same old field values before amending it.
        base_tables = tables(ROOT / "mod", {r["param"] for r in spec["rows"]})
        for row in spec["expected"]:
            table = base_tables[row["param"]]
            values = table.schema.decode(table.rows[row["id"]])
            if any(values[key] != value for key, value in row["set"].items()):
                raise RuntimeError("Preserved base ER fields differ from the installed owner snapshot")
        for row in new_rows:
            if row["id"] in base_tables[row["param"]].rows:
                raise RuntimeError("Private appended row already exists in the preserved base")
        if new_rows:
            staged = builder.main(True, False, append_only=WORK / "param_additions.json")
            receipt["addition_build"] = str(staged)
        if amended_rows:
            staged = builder.main(True, False, amend_only=WORK / "param_amendments.json")
            receipt["amendment_build"] = str(staged)
        receipt["state"] = "base_amended"
        record()
        if package:
            updated = copy.deepcopy(original_plan)
            updated["regulation_sha256"] = digest(ROOT / "mod/regulation.bin")
            rebuilt = builder.main(False, False, append_only=package / "rows.json")
            shutil.copy2(rebuilt / "regulation.bin", package / "mod/regulation.bin")
            shutil.copy2(rebuilt / "preservation.json", package / "preservation.json")
            write(package / "plan.json", updated)
            native.install(package, updated)
        # Update the isolated source spec so subsequent combined builds retain
        # these fixes without touching the frozen base or any other roster spec.
        updates = {(r["param"], r["id"]): r["set"] for r in spec["rows"]}
        path = tracked[0]
        roster = read(path)
        for row in roster["rows"]:
            if (row["param"], row["id"]) in updates:
                row["set"].update(updates[row["param"], row["id"]])
        roster_keys = {(row["param"], row["id"]) for row in roster["rows"]}
        for row in new_rows:
            if (row["param"], row["id"]) in roster_keys:
                raise RuntimeError("Private append already has a roster specification")
            roster["rows"].append(row)
        delta = read(tracked[1])
        final_tables = tables(ROOT / "mod", {r["param"] for r in spec["rows"]})
        for row in delta["rows"]:
            if (row["param"], row["id"]) in updates:
                row["body"] = final_tables[row["param"]].rows[row["id"]].hex()
        for row in new_rows:
            delta["rows"].append(dict(param=row["param"], id=row["id"], body=final_tables[row["param"]].rows[row["id"]].hex()))
        write(tracked[1], delta)
        package_metadata=read(OUT / 'native_package.json')
        package_metadata.update(added_rows=len(delta['rows']),current_delta_sha256=digest(tracked[1]))
        write(OUT / 'native_package.json',package_metadata)
        roster["source_delta_sha256"] = digest(tracked[1])
        write(path, roster)
        activation = read(tracked[2])
        activation["regulation_sha256"] = digest(ROOT / "mod/regulation.bin")
        activation["parameter_repair"] = str(backup.relative_to(ROOT))
        write(tracked[2], activation)
        specification_path = OUT / "regulation_spec.json"
        if specification_path.exists():
            from collections import Counter
            specification = read(specification_path)
            specification.update(rows=len(roster["rows"]),
                tables=dict(sorted(Counter(row["param"] for row in roster["rows"]).items())),
                installed_regulation_sha256=activation["regulation_sha256"])
            write(specification_path, specification)
        receipt.update(state="installed_runtime_unverified", after=digest(ROOT / "mod/regulation.bin"))
        record()
        write(WORK / "param_repair.json", receipt)
        for name in ("ai_repair.json", "ai_amendments.json"):
            report_path = WORK / name
            if report_path.exists():
                report = read(report_path)
                report.update(state="installed_runtime_unverified", parameter_repair=str(backup.relative_to(ROOT)),
                              installed_regulation_sha256=receipt["after"])
                write(report_path, report)
        print(f"Installed {len(spec['rows'])} ER row amendments; native selection preserved; {receipt['after']}")
    except Exception:
        receipt["state"] = "interrupted"
        record()
        # If the owned package is absent, restore the exact old base/cache and
        # reinstall its exact preserved outputs; never silently leave it removed.
        if package and not native.OWNED.exists():
            closed()
            shutil.copy2(backup / "original_native_base.bin", ROOT / "mod/regulation.bin")
            for name in ("plan.json", "preservation.json", "mod/regulation.bin"):
                shutil.copy2(backup / "native_cache" / name, package / name)
            native.install(package, original_plan)
            receipt["recovery"] = "original native package restored"
            record()
        raise


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--install", action="store_true")
    main(parser.parse_args().install)
