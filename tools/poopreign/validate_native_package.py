"""Read-only launch preflight: reject stale packages before native actors can spawn.

Only installed mod files and registry/controller data are used. No source game
installation is needed. This is structural validation, not a combat playtest.
"""
import json
import hashlib
from pathlib import Path
import subprocess
import sys

from native_encounters import ROOT,read,digest
from nightlord_designs import activation_error


def validate(root=ROOT,export=True):
    config_path = root/"data/poopreign/config.json"
    config = read(config_path) if config_path.exists() else {}
    manifest_path=root/"data/poopreign/native_manifest.json"
    if not manifest_path.exists():
        reason = activation_error(config)
        return [reason] if reason else []
    manifest=read(manifest_path)
    if reason := activation_error(config, manifest):
        return [reason]
    errors=[]
    if not manifest.get("installed"):errors.append("Native manifest is not installed")
    if not manifest.get("registry_files"):errors.append("Package has no registry validation receipt; regenerate it")
    runtime_path = root/"data/scaling_runtime.json"
    if runtime_path.exists():
        policy = read(root/"data/scaling.json")
        expected = hashlib.sha256(json.dumps(policy,sort_keys=True).encode()).hexdigest()
        runtime = read(runtime_path)
        if runtime.get("policy_sha256") != expected:
            errors.append("Central scaling policy changed without rebuilding the regulation")
        for relative, expected in runtime.get("matchup_inputs", {}).items():
            path = (root / relative).resolve()
            if not path.is_relative_to(root.resolve()) or not path.is_file() or digest(path) != expected:
                errors.append("Vanilla matchup changed without rebuilding the regulation: " + relative)
    for relative,expected in {**manifest.get("package_files",{}),**manifest.get("registry_files",{})}.items():
        path=(root/relative).resolve()
        if not path.is_relative_to(root.resolve()):errors.append("Invalid package path: "+relative);continue
        if not path.is_file() or digest(path)!=expected:errors.append("Missing or changed: "+relative)
    current=manifest.get("controller_eligibility",{})
    if export:
        output=root/"extracted/poopreign/launch_eligibility.json"
        output.parent.mkdir(parents=True,exist_ok=True)
        tool=root/"build/RelWithDebInfo/BossControllerTests.exe"
        if not tool.is_file():errors.append("Missing compiled registry validator: "+str(tool))
        else:
            result=subprocess.run([str(tool),"--export-eligibility",str(root/"bosses"),str(output)],capture_output=True,text=True)
            if result.returncode:errors.append("Runtime registry validation failed: "+result.stderr.strip())
            if result.returncode==0:current=read(output)
    pending={m["registry"] for e in manifest.get("encounters",[]) for m in e["members"]}
    checked=set()
    while pending:
        id_=pending.pop()
        if id_ in checked:continue
        checked.add(id_)
        controller=current.get(id_,{})
        if not controller.get("controller_loaded"):errors.append("No functional combat controller: "+id_);continue
        original=manifest.get("controller_eligibility",{}).get(id_)
        if original!=controller:errors.append("Controller contract changed since package generation: "+id_)
        pending.update(controller.get("dependencies",[]))
        pending.update(controller.get("reinforcements", []))
        model=controller.get("model","")
        for suffix in (() if controller.get("native_assets") else (".chrbnd.dcx",".anibnd.dcx",".behbnd.dcx","_h.texbnd.dcx")):
            file=root/"mod/chr"/(model+suffix)
            if not file.is_file() or file.stat().st_size<16:errors.append("Missing character asset: "+str(file.relative_to(root)))
    return sorted(set(errors))


if __name__=="__main__":
    try:errors=validate()
    except Exception as e:errors=[str(e)]
    if errors:
        print("POOPREIGN launch blocked: the installed encounter package is incomplete or stale.")
        for error in errors:print(" - "+error)
        print("Rebuild/restore the native package before launching; no game was started.")
        sys.exit(1)
    print("POOPREIGN native package: controller dependencies, character assets and installed file hashes verified.")
