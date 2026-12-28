"""Stage an incremental Judicator archer-release repair; never installs or launches.

Usage: python tools/ds3/stage_judicator_archers.py <successful c6325 build>
NRTOOL_PATH may select an isolated NrTool build. The generated install.ps1 is
for the coordinator to run later with Nightreign closed, after reviewing audit.json.
"""
import argparse
from collections import Counter
import copy
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess

ROOT = Path(__file__).resolve().parents[2]
TOOL = Path(os.environ.get("NRTOOL_PATH", str(ROOT / "tools/NrTool/bin/out/NrTool.exe")))


RELEASE_DUMMY = 220


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def write(path, value):
    path.write_text(json.dumps(value, indent=2) + "\n", encoding="utf-8")


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def nr(*args):
    result = subprocess.run([str(TOOL), *map(str, args)], cwd=ROOT,
                            capture_output=True, text=True, check=True)
    return result.stdout


def signatures(animations, selected, normalize_enable=False):
    result = Counter()
    for a in animations:
        for event in a["events"]:
            event = copy.deepcopy(event)
            if (normalize_enable and str(a["id"]) in selected and event["type"] == 2
                    and event["params"]["Behavior Judge ID"] == "310"):
                event["params"]["Enable"] = "True"
                # 2026-12-14: stand-in placement - source gallery dummies are 43-134 m away, so every release uses the
                # body-following Spine4 dummy 220 with attachment 1 (project-proven recipe: Pinwheel / Kalameet).
                event["params"]["Dummy Poly ID"] = str(RELEASE_DUMMY)
                event["params"]["Attachment Type"] = "1"
            result[(a["id"], json.dumps(event, sort_keys=True))] += 1
    return result


def stage(build):
    build = build.resolve()
    build.relative_to(ROOT / "extracted/ds3/build")
    assert read(build / "build_report.json")["status"] == "staged"
    patch = build / "archer_release_patch"
    patch.mkdir(exist_ok=True)
    source = ROOT / "extracted/ds3/src/c6280/files/c6280.anibnd.dcx"
    live = ROOT / "mod/chr/c6325.anibnd.dcx"
    sfx = ROOT / "mod/sfx/sfxbnd_c6325.ffxbnd.dcx"
    spec_path = ROOT / "extracted/sekiro/roster_specs/c6325.json"
    watched = [live, sfx, spec_path, ROOT / "mod/chr/c6325.chrbnd.dcx"]
    hashes = {str(p.relative_to(ROOT)).replace("\\", "/"): sha(p) for p in watched}
    # All effect models/animations already exist: the fresh opt-in animated-FX
    # build must reproduce the installed bundle exactly. No VFX install is needed.
    assert sha(sfx) == sha(build / "package/sfx/sfxbnd_c6325.ffxbnd.dcx")
    config = read(build / "projectile_events.json")
    selected = {k: [310] for k, judges in config["animations"].items() if 310 in judges}
    assert "1003025" in selected
    config.update(animations=selected, force_enable=True, replace_existing=True,
                  release_dummy={"310": RELEASE_DUMMY}, attach_type=1)
    write(patch / "projectile_events.json", config)
    staged = patch / "c6325.anibnd.dcx"
    shutil.copy2(live, staged)
    nr("tae-dump", live, "NR", "--json", patch / "before.json")
    nr("tae-projectiles", source, build / "donor/c4350.anibnd.dcx.unpacked/c4350.tae",
       patch / "projectile_events.json", staged, patch / "conversion.json")
    nr("tae-dump", staged, "NR", "--json", patch / "after.json")
    before, after = read(patch / "before.json"), read(patch / "after.json")
    # Stronger than checking event counts: no event or parameter other than the
    # selected Enable fields may change, including duplicate events/death mist.
    assert signatures(before, selected, True) == signatures(after, selected)
    assert [(a["id"], a["file"], a["header"]) for a in before] == [
        (a["id"], a["file"], a["header"]) for a in after]
    nr("flver-mesh-dump", ROOT / "mod/chr/c6325.chrbnd.dcx", patch / "mesh.json")
    nr("flver-mesh-dump", source.with_name("c6280.chrbnd.dcx"), patch / "source_mesh.json")
    mesh = read(patch / "mesh.json")
    dummies = {d["id"]: d for d in mesh["dummies"]}
    source_ids = {d["id"] for d in read(patch / "source_mesh.json")["dummies"]}
    releases = {}
    for a in after:
        if str(a["id"]) not in selected:
            continue
        events = [e for e in a["events"] if e["type"] == 2
                  and e["params"]["Behavior Judge ID"] == "310"]
        assert all(e["params"]["Enable"] == "True" for e in events)
        ids = {int(e["params"]["Dummy Poly ID"]) for e in events}
        assert ids == {RELEASE_DUMMY} and RELEASE_DUMMY in dummies, "stand-in release dummy missing"
        releases[a["id"]] = {"events": len(events), "missing_source_dummies": sorted(ids - dummies.keys())}
    assert releases[1003025] == {"events": 27, "missing_source_dummies": []}
    rows = {(r["param"], r["id"]): r["set"] for r in read(spec_path)["rows"]}
    assert rows["BehaviorParam", 263250310]["refId"] == 1106280310
    links = {310: (312, -1), 312: (313, -1), 313: (317, 314),
             314: (315, -1), 315: (-1, -1), 317: (316, 314), 316: (-1, -1)}
    for short_id, (hit, interval) in links.items():
        bullet = rows["Bullet", 1106280000 + short_id]
        assert bullet["HitBulletID"] == (1106280000 + hit if hit > 0 else -1)
        assert bullet["intervalCreateBulletId"] == (1106280000 + interval if interval > 0 else -1)
        assert ("AtkParam_Npc", bullet["atkId_Bullet"]) in rows
    arrow = rows["Bullet", 1106280315]
    assert arrow["initVellocity"] == 40 and arrow["homingAngle"] == 2400
    assert rows["AtkParam_Npc", arrow["atkId_Bullet"]]["atkPhys"] == 328
    assert all(sha(ROOT / name) == digest for name, digest in hashes.items()), "Live prerequisites changed; restage"
    timing = read(patch / "conversion.json")
    audit = {"status": "STAGED_RUNTIME_PENDING", "releases": releases,
             "conversion": timing, "only_event_change": "Enable=True on archer judge 310",
             "all_other_events_and_animation_headers_preserved": True,
             "installed_sfx_matches_full_animated_build": True,
             "arrow_phys": 328, "source_gallery_offsets_m": {str(i): dummies[i]["position"]
                 for i in sorted({int(e["params"]["Dummy Poly ID"]) for a in after if a["id"] == 1003025
                                  for e in a["events"] if e["type"] == 2})},
             "prerequisite_sha256": hashes, "staged_sha256": sha(staged),
             "open": ["Attachment type 2 / offset -1 runtime semantics remain unverified.",
                      "Gallery dummy positions span 43-134 m, Y -1.7 to -4.2; arena adaptation unresolved.",
                      "Other ritual source clips reference missing dummies (see releases).",
                      "Native false Enable values also occur; gameplay must confirm the opt-in enable fix."]}
    write(patch / "audit.json", audit)
    # Exact, reviewable single-file installation, deferred to Claude. This script
    # is written as text only; this staging tool never executes it.
    installer = """$ErrorActionPreference = 'Stop'
if (Get-Process -Name nightreign -ErrorAction SilentlyContinue) { throw 'Close Nightreign first' }
$patchDir = $PSScriptRoot
$repoDir = (Resolve-Path -LiteralPath (Join-Path $patchDir '../../../../..')).Path
$audit = Get-Content -Raw -LiteralPath (Join-Path $patchDir 'audit.json') | ConvertFrom-Json
foreach ($item in $audit.prerequisite_sha256.PSObject.Properties) {
    $target = Join-Path $repoDir $item.Name
    if ((Get-FileHash -LiteralPath $target).Hash -ne $item.Value) { throw "Changed prerequisite: $target; restage" }
}
$sourceFile = Join-Path $patchDir 'c6325.anibnd.dcx'
if ((Get-FileHash -LiteralPath $sourceFile).Hash -ne $audit.staged_sha256) { throw 'Staged hash mismatch' }
$targetFile = Join-Path $repoDir 'mod/chr/c6325.anibnd.dcx'
Copy-Item -LiteralPath $targetFile -Destination (Join-Path $patchDir 'c6325.before_install.anibnd.dcx')
Copy-Item -LiteralPath $sourceFile -Destination $targetFile
if ((Get-FileHash -LiteralPath $targetFile).Hash -ne $audit.staged_sha256) { throw 'Installed hash mismatch' }
Write-Output 'Installed only Judicator archer release events; no regulation/DLL/definitions changed.'
"""
    (patch / "install.ps1").write_text(installer, encoding="utf-8")
    print(f"{timing['events']} archer events staged; 1003025: 27 releases, all dummies present.")
    print(patch / "audit.json")
    return patch


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("build", type=Path)
    stage(parser.parse_args().build)
