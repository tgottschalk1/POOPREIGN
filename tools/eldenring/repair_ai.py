"""Rebuild original ER AI and its engine entry-point tables; no game launch.

Installs only owned AI bundles with --install. Parameter changes are exported
for the combined regulation builder, never written directly into regulation.
"""
import argparse
from datetime import datetime
import json
from pathlib import Path
import shutil

from archive import regulation, dictionary
from install_bosslab import closed
from lua_bindings import build_bundle, metadata
from lua50 import inspect_chunk
from param_codec import Table, schema_for
from repair_binder_layout import atomic, sha
from soulstruct.containers import Binder
from source_data import SourceParams
from lua_chunk import parse, globals_used
import hashlib
import struct

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "extracted/eldenring/integration"
WORK = ROOT / "extracted/eldenring/full_repair"


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def bindings(binder):
    strings, code, names, goals = set(), [], [], []
    global_reads, global_writes, goal_values = set(), set(), {}
    for entry in binder.entries:
        raw = entry.get_uncompressed_data()
        extension = Path(entry.path).suffix.lower()
        if raw[:5] == b"\x1bLua\x50":
            info = inspect_chunk(raw)
            node = parse(raw)
            used = globals_used(node)
            global_reads.update(used["reads"])
            global_writes.update(used["writes"])
            goal_values.update({k: v for k, v in used["constants"].items() if k.startswith("GOAL_")})
            # The adapter adds definitions before the complete original stream.
            # Compare that original stream, and all original combat prototypes.
            prefix = 0
            while prefix + 1 < len(node["code"]):
                load, setglobal = node["code"][prefix:prefix + 2]
                if load & 63 != 1 or setglobal & 63 != 7 or load >> 24 or setglobal >> 24:
                    break
                name = node["constants"][(setglobal >> 6) & 262143]
                if not isinstance(name, str) or not name.startswith("GOAL_"):
                    break
                prefix += 2
            if prefix:
                original = node["code"][prefix:]
                info["instructions"][-1] = hashlib.sha256(struct.pack("<" + "I" * len(original), *original)).hexdigest()
            strings.update(info["strings"])
            code.extend(info["instructions"])
        elif extension in (".luainfo", ".luagnl"):
            ids, table = metadata(raw, extension)
            names.extend(s for _, s in table)
            if ids:
                goals.extend(struct.unpack_from("<I", raw, at)[0] for at in ids)
    return dict(missing_names=sorted(set(names) - strings), exported_names=len(set(names)),
                instructions=code, goals=goals, defined_goal_constants=goal_values,
                unresolved_private_goals=sorted(k for k in global_reads - global_writes
                    if k.startswith("GOAL_") and any(str(n) in k for n in range(600031, 600061))))


def main(install=False):
    if install:
        closed()
    WORK.mkdir(parents=True, exist_ok=True)
    native_path, partial_path = OUT / "native_package.json", OUT / "installed_partial.json"
    native, partial = read(native_path), read(partial_path)
    identities = read(ROOT / "content/eldenring/runtime_ids.json")
    battle = {int(k): v for k, v in identities["battle_goals"].items()}
    logic = {int(k): v for k, v in identities["logic_goals"].items()}
    if battle != {int(k): v for k, v in native["ai_goal_map"].items()} or logic[10000] != native["logic_goal"]:
        raise RuntimeError("Existing ER battle/generic logic IDs must remain stable")
    occupied = set(dictionary(ROOT, "NR"))
    backup = WORK / ("ai-" + datetime.now().strftime("%Y%m%d-%H%M%S"))
    backup.mkdir()
    for path in (native_path, partial_path):
        shutil.copy2(path, backup / path.name)
    report = dict(state="preparing", bundles=[], files=[], backup=str(backup), game_launched=False)

    def record():
        atomic(backup / "receipt.json", (json.dumps(report, indent=2) + "\n").encode())

    record()
    try:
        for kind, mapping in (("battle", battle), ("logic", logic)):
            for old, new in sorted(mapping.items()):
                name = f"{new:06d}_{kind}.luabnd.dcx"
                relative = "mod/script/" + name
                if "/script/" + name in occupied:
                    raise RuntimeError("ER AI ID collides with native resource: " + name)
                source_path = ROOT / "extracted/eldenring/source/files/script" / f"{old:06d}_{kind}.luabnd.dcx"
                target = ROOT / relative
                expected = partial["files"].get(relative)
                current = sha(target.read_bytes()) if target.exists() else None
                if current != expected:
                    raise RuntimeError("AI destination is unowned or changed: " + relative)
                source_info = bindings(Binder.from_path(source_path))
                raw, edits = build_bundle(source_path, old, new, kind, battle, logic)
                after = bindings(Binder.from_bytes(raw))
                # An original table can export engine-provided names. Require
                # that relocation introduces no NEW unresolved entry points.
                if len(after["missing_names"]) > len(source_info["missing_names"]):
                    raise RuntimeError("Relocated AI entry points do not resolve: " + name)
                if source_info["instructions"] != after["instructions"]:
                    raise RuntimeError("Original AI instructions changed: " + name)
                if after["unresolved_private_goals"]:
                    raise RuntimeError("Private goal constants undefined: " + name)
                before = bindings(Binder.from_path(target)) if target.exists() else None
                report["bundles"].append(dict(source=old, runtime=new, kind=kind,
                    previous_missing_names=before["missing_names"] if before else None,
                    missing_names=after["missing_names"], exported_names=after["exported_names"],
                    defined_goal_constants=after["defined_goal_constants"],
                    instruction_streams_preserved=True, relocations=edits))
                staged = OUT / "package/script" / name
                if staged.exists():
                    shutil.copy2(staged, backup / ("staged_" + name))
                staged.parent.mkdir(parents=True, exist_ok=True)
                atomic(staged, raw)
                item = dict(path=relative, previous=current, installed=sha(raw), state="staged")
                report["files"].append(item)
                record()
                if install:
                    closed()
                    if (sha(target.read_bytes()) if target.exists() else None) != expected:
                        raise RuntimeError("Concurrent AI destination edit: " + relative)
                    if target.exists():
                        shutil.copy2(target, backup / name)
                    atomic(target, raw)
                    partial["files"][relative] = sha(raw)
                    atomic(partial_path, (json.dumps(partial, indent=2) + "\n").encode())
                    item["state"] = "installed"
                    record()
                print(f"{old:06d} -> {new:06d} {kind}: {after['exported_names']} entry points, "
                      f"{len(after['missing_names'])} unresolved; original instructions preserved", flush=True)
        # Export specialized-logic amendments for every isolated source think
        # row, including encounter helpers. No native/shared row is amended.
        source = SourceParams((ROOT / "extracted/eldenring/inspection/regulation.parambnd.dcx").read_bytes(), ROOT)
        binder = Binder.from_bytes(regulation(ROOT / "mod", "NR"))
        entry = next(e for e in binder.entries if e.stem == "NpcThinkParam")
        table = Table(entry.get_uncompressed_data(), schema_for(ROOT, "NR", "NpcThinkParam", int(binder.signature)))
        amendments, expected = [], []
        for old, new in native["think_map"].items():
            fields = source.fields("NpcThinkParam", int(old))
            desired = logic.get(fields["logicId"], fields["logicId"])
            installed = table.schema.decode(table.rows[new])
            if installed["logicId"] != desired:
                amendments.append(dict(param="NpcThinkParam", id=new, amend_existing=True, set={"logicId": desired}))
                expected.append(dict(param="NpcThinkParam", id=new, logicId=installed["logicId"]))
        plan = dict(rows=amendments, expected=expected, installed=install and not amendments,
                    source="Original ER NpcThinkParam.logicId, isolated runtime mapping")
        atomic(WORK / "ai_amendments.json", (json.dumps(plan, indent=2) + "\n").encode())
        if install:
            native["logic_goal_map"] = {str(k): v for k, v in logic.items()}
            native["ai_binding_repair"] = str(backup.relative_to(ROOT))
            atomic(native_path, (json.dumps(native, indent=2) + "\n").encode())
        report.update(state=("installed_parameter_amendments_pending" if amendments else "installed_runtime_unverified") if install else "staged",
                      parameter_amendments=len(amendments))
        record()
        atomic(WORK / "ai_repair.json", (backup / "receipt.json").read_bytes())
        print(f"{report['state']}: {len(report['bundles'])} original AI bundles; {len(amendments)} logic amendments staged")
    except Exception:
        report["state"] = "interrupted"
        record()
        raise


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--install", action="store_true")
    main(parser.parse_args().install)
