"""Install isolated original resources and explicitly disabled encounter entries.

No game, compiler, build, simulation or test tool is invoked. Shared material,
effect and regulation outputs remain staged. This is not an encounter-completion
switch: original event phases and conflicting combat dependencies are unresolved.
"""
import hashlib
import json
import os
from pathlib import Path
import subprocess

from binder_layout import require_alignment

ROOT=Path(__file__).resolve().parents[2]
OUT=ROOT / "extracted/eldenring/integration"
PACKAGE=OUT / "package"


def sha(raw):return hashlib.sha256(raw).hexdigest()


def main():
    running=subprocess.check_output(["tasklist","/FI","IMAGENAME eq nightreign.exe","/FO","CSV"],text=True)
    if "nightreign.exe" in running.lower():raise RuntimeError("Nightreign is running; no installation permitted")
    previous_path=OUT / "installed_partial.json"
    previous=json.loads(previous_path.read_text()) if previous_path.exists() else {"files":{}}
    native=json.loads((OUT / "native_package.json").read_text())
    models=json.loads((OUT / "model_map.json").read_text())
    recipes=json.loads((ROOT / "content/eldenring/encounters.json").read_text(encoding="utf-8"))["encounters"]
    shared_audio={models[model]:models[recipe["resource_models"][0]] for recipe in recipes
                  if len(recipe.get("resource_models",[]))==1 for model in recipe["models"]}
    planned={}
    for directory in ("chr","action"):
        for path in (PACKAGE / directory).rglob("*"):
            if path.is_file():planned[ROOT / "mod" / path.relative_to(PACKAGE)]=path.read_bytes()
    for goal in native["ai_goal_map"].values():
        path=PACKAGE / "script" / f"{goal:06d}_battle.luabnd.dcx"
        planned[ROOT / "mod/script" / path.name]=path.read_bytes()
    for goal in native.get("logic_goal_map", {"10000": native["logic_goal"]}).values():
        path=PACKAGE / "script" / f"{goal:06d}_logic.luabnd.dcx"
        planned[ROOT / "mod/script" / path.name]=path.read_bytes()
    for record in native["effects"]:
        path=PACKAGE / record["destination"]
        planned[ROOT / "mod" / record["destination"]]=path.read_bytes()
    for model in models.values():
        config=PACKAGE / "audio" / model / "audio.json"
        alias=False
        if not config.exists() and model in shared_audio:
            config=PACKAGE / "audio" / shared_audio[model] / "audio.json"
            alias=True
        if not config.exists():continue
        data=json.loads(config.read_text())
        if alias:
            data["model"]=model
            data["source_resource_alias"]=shared_audio[model]
        planned[ROOT / "mod/audio" / model / "audio.json"]=(json.dumps(data,indent=2)+"\n").encode("utf-8")
        samples={f for events in data["clips"].values() for event in events for f in event["files"]}
        for filename in sorted(samples):
            if Path(filename).name!=filename:raise ValueError("Audio sample must be inside its model directory")
            planned[ROOT / "mod/audio" / model / filename]=(config.parent / filename).read_bytes()
    entries=json.loads((OUT / "catalog.json").read_text())["entries"]
    for entry in entries:
        definition=json.loads((PACKAGE / entry["definition"]).read_text(encoding="utf-8"))
        definition.pop("source_encounter",None)
        definition["source_recipe"]="content/eldenring/encounters.json#"+entry["id"]
        definition["status"]="PARTIAL_BLOCKED"
        definition["spawnable"]=False
        definition["limitations"]=[
            "Original encounter EMEVD, phase transitions, helper lifetimes, cutscenes and arena dependencies are not executing.",
            "Append-only parameter specification is exported; regulation has not been built or installed.",
            "Original material/common-effect additions are staged; conflicting shared combat/effect rows remain unresolved.",
            "Available independent source audio cues are imported; conditional Wwise routing and music are incomplete.",
            "Native AI/HKS, Havok, animation events and all combat remain untested."]
        definition["notes"]=" ".join(definition["limitations"])
        planned[ROOT / entry["definition"]]=(json.dumps(definition,indent=2,ensure_ascii=False)+"\n").encode("utf-8")
        entry["status"]=definition["status"]
    # Refuse edits to files not owned by a prior run of this isolated installer.
    for destination,raw in planned.items():
        if destination.name.endswith(".dcx"):
            require_alignment(raw)
        relative=destination.relative_to(ROOT).as_posix()
        if destination.exists() and sha(destination.read_bytes()) not in (sha(raw),previous["files"].get(relative)):
            raise ValueError(f"Refusing to replace an unowned/changed resource: {relative}")
    catalog_path=ROOT / "data/enemies.json"
    before=catalog_path.read_bytes()
    if previous.get("catalog_sha256")!=sha(before):
        dirty=subprocess.run(["git","diff","--quiet","--","data/enemies.json"],cwd=ROOT)
        if dirty.returncode:raise RuntimeError("Catalog has unrelated uncommitted edits; leave registration staged")
    catalog=json.loads(before)
    existing={e["id"]:e for e in catalog["entries"]}
    owned=set(previous.get("entry_ids",[]))
    for entry in entries:
        if entry["id"] in existing:
            if entry["id"] not in owned:raise ValueError("Existing registry identity is not owned by this import")
            existing[entry["id"]].update(entry)
        else:catalog["entries"].append(entry)
    backup=OUT / "catalog_before_partial.json"
    if not backup.exists():backup.write_bytes(before)
    report={"state":"ISOLATED_RESOURCES_INSTALLED_ENTRIES_DISABLED","files":dict(previous["files"]),
            "entry_ids":[e["id"] for e in entries],
            "deferred":["mod/regulation.bin","mod/material/allmaterial.matbinbnd.dcx",
                        "mod/sfx/sfxbnd_commoneffects.ffxbnd.dcx","mod/sfx/sfxbnd_commoneffects_dlc01.ffxbnd.dcx"],
            "tests_builds_games_run":False}
    # Recheck after the read/preflight phase, before the first live write.
    running=subprocess.check_output(["tasklist","/FI","IMAGENAME eq nightreign.exe","/FO","CSV"],text=True)
    if "nightreign.exe" in running.lower():raise RuntimeError("Nightreign started; install aborted")
    for destination,raw in planned.items():
        destination.parent.mkdir(parents=True,exist_ok=True)
        # Exclusive creation for new paths; hash ownership is re-read for updates.
        if destination.exists():
            relative=destination.relative_to(ROOT).as_posix()
            current=sha(destination.read_bytes())
            if current==sha(raw):report["files"][relative]=current;continue
            if current!=previous["files"].get(relative):raise RuntimeError(f"Concurrent resource edit: {relative}")
            temporary=destination.with_name(destination.name+".eldenring.tmp")
            with temporary.open("xb") as stream:stream.write(raw)
            os.replace(temporary,destination)
        else:
            with destination.open("xb") as stream:stream.write(raw)
        report["files"][destination.relative_to(ROOT).as_posix()]=sha(raw)
        # Persist ownership after each write so an interrupted install is resumable.
        previous_path.write_text(json.dumps(report,indent=2)+"\n")
    if catalog_path.read_bytes()!=before:raise RuntimeError("Catalog changed during installation; registration deferred")
    raw=(json.dumps(catalog,indent=2,ensure_ascii=True)+"\n").encode("utf-8")
    temporary=catalog_path.with_name(catalog_path.name+".eldenring.tmp")
    with temporary.open("xb") as stream:stream.write(raw)
    os.replace(temporary,catalog_path)
    report["catalog_sha256"]=sha(raw)
    previous_path.write_text(json.dumps(report,indent=2)+"\n")
    print(f"Installed {len(report['files'])} isolated resource/config files and registered {len(entries)} disabled partial entries.")
    print("No regulation build/install, shared-resource replacement, game launch or tests performed.")


if __name__=="__main__":main()
