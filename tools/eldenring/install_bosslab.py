"""Install original ER actors for manual Boss Lab spawning, without launching/tests.

When rows are missing, the native POOPREIGN package is uninstalled and
reinstalled around its preserved base using its exact cached map/event outputs
and rows. Existing identical ER rows are retained. No selector simulation or
controller test executable is invoked. Regulation appends use the established
combined-regulation builder.
"""
import argparse
import copy
from datetime import datetime
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

from binder_layout import require_alignment

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "extracted/eldenring/integration"


def read(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def closed():
    running = subprocess.check_output(["tasklist", "/FI", "IMAGENAME eq nightreign.exe", "/FO", "CSV"], text=True)
    if "nightreign.exe" in running.lower():
        raise RuntimeError("Nightreign is running; installation deferred")


def pending_rows():
    """A later combined build may already have consumed the staged ER spec."""
    from archive import regulation
    from param_codec import Table, schema_for
    from soulstruct.containers import Binder
    binder = Binder.from_bytes(regulation(ROOT / "mod", "NR"))
    files = {entry.stem: entry for entry in binder.entries}
    tables, pending = {}, []
    for row in read(ROOT / "extracted/sekiro/roster_specs/cEldenRing.json")["rows"]:
        name = row["param"]
        if name not in tables:
            tables[name] = Table(files[name].get_uncompressed_data(), schema_for(ROOT, "NR", name, int(binder.signature)))
        table = tables[name]
        if row["id"] not in table.rows:
            pending.append(row)
            continue
        fields = table.schema.decode(table.rows[row["id"]])
        if any(fields[key] != value for key, value in row["set"].items()):
            raise RuntimeError(f"Existing ER row differs from the staged source: {name} {row['id']}")
    return pending


def definitions():
    native = read(OUT / "native_package.json")
    params = read(OUT / "params.json")["encounters"]
    models = read(OUT / "model_map.json")
    settings = read(ROOT / "content/eldenring/lab_actors.json")
    defaults = read(ROOT / "content/eldenring/entry_actors.json")
    recipes = read(ROOT / "content/eldenring/encounters.json")["encounters"]
    entries = []
    for recipe in recipes:
        key = recipe["id"].split(".", 1)[1]
        override = settings["entry_overrides"].get(key, {})
        entries.append(dict(encounter=key, id=recipe["id"], entity_id=override.get("entity_id", defaults[key]),
                            name=override.get("name", recipe["name"]), category=recipe["category"]))
    for extra in settings["additional_actors"]:
        recipe = next(r for r in recipes if r["id"] == "er." + extra["encounter"])
        entries.append({**extra, "category": recipe["category"]})
    planned, catalog = {}, []
    for entry in entries:
        actor = next(a for a in params[entry["encounter"]]["actors"] if a["entity_id"] == entry["entity_id"])
        if actor.get("dummy") or actor["think_param"] <= 1:
            raise ValueError("Cannot expose an event dummy as a combat actor: " + entry["id"])
        model = models[actor["model"]]
        definition = copy.deepcopy(read(ROOT / "bosses/EldenRing" / entry["encounter"] / "boss.json"))
        definition.update(id=entry["id"], display_name=entry["name"], health_bar_name=entry["name"],
                          source_game=entry["category"], status="IMPORTING", spawnable=True,
                          encounter_role="lab-only", source_chr=actor["model"])
        definition["spawn"] = dict(model=model, npc_param=native["npc_map"][str(actor["npc_param"])],
                                   think_param=native["think_map"][str(actor["think_param"])], chara_init_param=-1)
        definition["source_actor"] = {k: actor[k] for k in ("entity_id", "model", "npc_param", "think_param")}
        definition["limitations"] = [
            "Manual original-actor spawn; the complete encounter is not implemented.",
            "Original map events, automatic phases, cutscenes, helpers and arena mechanics are not running.",
            "Shared effects, player grabs and encounter ownership remain under repair.",
            "Original AI and source music are installed; per-actor combat evidence and remaining fidelity checks are recorded in docs/ELDEN_RING_REPAIR_AUDIT.md.",
            "Rendering, complete movesets and multiplayer are not certified by short combat probes."]
        definition["notes"] = " ".join(definition["limitations"])
        for field in ("controller", "successor", "companions", "intro"):
            definition.pop(field, None)
        folder = entry["id"].split(".", 1)[1].replace(".", "_")
        relative = f"bosses/EldenRing/{folder}/boss.json"
        planned[relative] = (json.dumps(definition, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
        catalog.append(dict(id=entry["id"], display_name=entry["name"], source_game=entry["category"],
                            model=model, source_chr=actor["model"], kind="boss", origin="import", status="IMPORTING",
                            spawnable=True, encounter_role="lab-only", definition=relative, notes=definition["notes"]))
    return planned, catalog


def main(install=False):
    closed()
    if (OUT / "bosslab_install.json").exists():
        raise RuntimeError("A Boss Lab installation receipt already exists; inspect it before updating")
    planned, entries = definitions()
    missing = pending_rows()
    shared = read(OUT / "shared_assets.json")
    if shared["missing_materials"]:
        raise ValueError("Original materials are still missing")
    # Shared banks were staged by appending to preserved NR banks. Require the
    # same inputs before installing; never replace another roster's later edits.
    from archive import Archive
    archive = None
    for relative, base in shared["bases"].items():
        target = ROOT / "mod" / relative
        if base["installed_override"]:
            if not target.is_file() or digest(target) != base["sha256"]:
                raise RuntimeError("Shared material/effect base changed: " + relative)
        else:
            if target.exists():
                raise RuntimeError("Unowned shared override exists: " + relative)
            if archive is None:
                archive = Archive(os.environ.get("NR_GAME_DIR", "C:/Program Files (x86)/Steam/steamapps/common/ELDEN RING NIGHTREIGN/Game"),
                                  "nightreign.exe", ROOT / "extracted/eldenring/native_headers")
            if hashlib.sha256(archive.read("/" + relative)).hexdigest() != base["sha256"]:
                raise RuntimeError("Native shared resource changed: " + relative)
        data = (OUT / "package" / relative).read_bytes()
        require_alignment(data)
        planned["mod/" + relative] = data
    previous = read(OUT / "installed_partial.json")
    for relative in planned:
        target = ROOT / relative
        if relative.startswith("bosses/") and target.exists() and digest(target) != previous["files"].get(relative):
            raise RuntimeError("ER definition changed outside its installer: " + relative)
    catalog_path = ROOT / "data/enemies.json"
    catalog_bytes = catalog_path.read_bytes()
    catalog = json.loads(catalog_bytes)
    by_id = {e["id"]: e for e in catalog["entries"]}
    for entry in entries:
        if entry["id"] in by_id:
            if entry["id"] not in previous["entry_ids"]:
                raise RuntimeError("Unowned registry identity: " + entry["id"])
            by_id[entry["id"]].update(entry)
        else:
            catalog["entries"].append(entry)
    planned["data/enemies.json"] = (json.dumps(catalog, indent=2) + "\n").encode("utf-8")
    sys.path.insert(0, str(ROOT / "tools/poopreign"))
    sys.path.insert(0, str(ROOT / "tools/convert"))
    import native_encounters as native
    import build_sekiro_regulation as regulation
    package = None
    if native.OWNED.exists():
        manifest = read(native.MANIFEST)
        staging = ROOT / "extracted/poopreign/native_package" / str(manifest["seed"])
        plan = read(staging / "plan.json")
        if plan["night"] != manifest["night"] or plan["seed"] != manifest["seed"]:
            raise RuntimeError("Cached native package differs from the installation")
        for relative, expected in manifest["package_files"].items():
            if digest(ROOT / relative) != expected or digest(staging / relative) != expected:
                raise RuntimeError("Native package or its cached output changed: " + relative)
        if any(p in manifest["registry_files"] for p in planned):
            raise RuntimeError("ER activation would alter a native encounter dependency")
        package = (staging, plan)
    if not install:
        print(f"Prepared {len(entries)} manual ER actor definitions and {len(shared['bases'])} shared banks; nothing installed")
        return
    backup = OUT / ("bosslab-" + datetime.now().strftime("%Y%m%d-%H%M%S"))
    backup.mkdir()
    receipt = dict(state="preparing", entry_ids=[e["id"] for e in entries], files={},
                   tests_run=False, game_launched=False, backup=str(backup))
    for relative in planned:
        target = ROOT / relative
        receipt["files"][relative] = dict(previous=digest(target) if target.exists() else None)
        if target.exists():
            dest = backup / relative
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(target, dest)
    shutil.copy2(ROOT / "mod/regulation.bin", backup / "installed_regulation.bin")
    if package:
        staging, plan = package
        shutil.copy2(staging / "mod/regulation.bin", backup / "cached_native_regulation.bin")
        shutil.copy2(staging / "plan.json", backup / "cached_native_plan.json")
        journal = read(native.OWNED)
        reg = next(f for f in journal["files"] if f["path"] == "mod/regulation.bin")
        shutil.copy2(reg["backup"], backup / "previous_native_base.bin")
    def record():
        (OUT / "bosslab_install.json").write_text(json.dumps(receipt, indent=2) + "\n")
    record()
    try:
        closed()
        if package and missing:
            native.uninstall()
        if missing:
            spec = backup / "missing_rows.json"
            spec.write_text(json.dumps({"rows": missing}, indent=1) + "\n")
            regulation.main(True, False, append_only=spec)
        else:
            print("All 4,328 staged ER rows already match the installed regulation; retaining its exact bytes", flush=True)
        receipt["new_rows"] = len(missing)
        receipt["state"] = "regulation_installed"
        record()
        if package and missing:
            plan = copy.deepcopy(plan)
            plan["regulation_sha256"] = digest(ROOT / "mod/regulation.bin")
            work = regulation.main(False, False, append_only=staging / "rows.json")
            shutil.copy2(work / "regulation.bin", staging / "mod/regulation.bin")
            shutil.copy2(work / "preservation.json", staging / "preservation.json")
            (staging / "plan.json").write_text(json.dumps(plan, indent=1) + "\n")
            native.install(staging, plan)
        elif missing:
            subprocess.run([sys.executable, str(ROOT / "tools/poopreign/index_installed_content.py")], check=True)
        if catalog_path.read_bytes() != catalog_bytes:
            raise RuntimeError("Catalog changed concurrently; activation aborted")
        closed()
        for relative, data in planned.items():
            target = ROOT / relative
            expected = receipt["files"][relative]["previous"]
            if (digest(target) if target.exists() else None) != expected:
                raise RuntimeError("Concurrent edit during installation: " + relative)
            target.parent.mkdir(parents=True, exist_ok=True)
            temp = target.with_name(target.name + ".erlab.tmp")
            with temp.open("xb") as stream:
                stream.write(data)
            os.replace(temp, target)
            receipt["files"][relative]["installed"] = digest(target)
            record()
        receipt.update(state="installed_untested", regulation_sha256=digest(ROOT / "mod/regulation.bin"))
        record()
        print(f"Installed {len(entries)} manual ER actors. Original encounter scripting remains incomplete; no game/tests run.")
    except Exception:
        receipt["state"] = "interrupted"
        record()
        # Preserve a concrete recovery receipt; never hide a partial installation.
        print(f"Installation interrupted; recovery snapshots: {backup}", file=sys.stderr)
        raise


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--install", action="store_true")
    main(parser.parse_args().install)
