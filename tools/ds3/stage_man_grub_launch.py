"""Stage a projectile-only Man-Grub launch-frame candidate, never install/launch.

The source weapon twist is not reproduced by the imported behavior graph. Keep
the staff/charge dummy untouched; append an oriented copy following the staff
at the same tip, facing forward at release. Attachment 1 uses the project's tested
Pinwheel release recipe. This is a runtime-pending candidate, not proof of the
cause of the screenshot's vertical column. NRTOOL_PATH must select an NrTool
with flver-launch-dummy. Rerun after any c6329 model/TAE/animation rebuild.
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

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
TOOL = Path(os.environ.get("NRTOOL_PATH", str(ROOT / "extracted/ds3/man_grub_launch_20261213/nrtool/NrTool.exe")))
CLIP, JUDGE, DUMMY = 2003000, 110, 9410


def read(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def write(path, value):
    Path(path).write_text(json.dumps(value, indent=2) + "\n", encoding="utf-8")


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def nr(*args):
    result = subprocess.run([str(TOOL), *map(str, args)], cwd=ROOT / "tools/smithbox",
                            env={**os.environ, "NR_SMITHBOX_DIR": str(ROOT / "tools/smithbox")},
                            capture_output=True, text=True)
    if result.returncode:
        raise RuntimeError(f"NrTool {args[0]} failed:\n{result.stdout}\n{result.stderr}")
    return result.stdout


def release_frame(mesh, skeleton, clip, time=2.5):
    import local_logging
    local_logging.configure()
    import render_pose
    pose = render_pose.pose(skeleton, clip, time / clip["spline"]["frameDuration"])
    binds = [np.array(b).reshape(4, 4).T for b in mesh["bind"]]
    source = next(d for d in mesh["dummies"] if d["id"] == 10)
    parent, attach = source["parent"], source["attach"]
    old_frame = pose[mesh["nodes"][attach]] @ np.linalg.inv(binds[attach]) @ binds[parent]
    old_position = (old_frame @ [*source["position"], 1])[:3]
    old_forward = old_frame[:3, :3] @ source["forward"]
    old_forward /= np.linalg.norm(old_forward)
    new_frame = old_frame
    inv = np.linalg.inv(new_frame)
    forward = inv[:3, :3] @ [0, 0, -1]
    forward /= np.linalg.norm(forward)
    up = inv[:3, :3] @ [0, 1, 0]
    up -= forward * np.dot(forward, up)
    up /= np.linalg.norm(up)
    config = {"id": DUMMY, "source_dummy": 10, "parent": parent, "attach": attach,
              "position": source["position"], "forward": forward.tolist(), "upward": up.tolist()}
    # Compression leaves about 6e-5 scale error; normalize the new local basis.
    assert np.allclose(new_frame[:3, :3].T @ new_frame[:3, :3], np.eye(3), atol=2e-4)
    assert np.allclose((new_frame @ [*config["position"], 1])[:3], old_position, atol=1e-6)
    check_forward = new_frame[:3, :3] @ config["forward"]
    assert np.allclose(check_forward / np.linalg.norm(check_forward), [0, 0, -1], atol=1e-6)
    return config, {"time_s": time, "source_position_m": old_position.tolist(),
                    "source_forward": old_forward.tolist(), "candidate_forward": [0, 0, -1],
                    "source_forward_degrees_from_actor": float(np.degrees(np.arccos(-old_forward[2]))),
                    "method": "pose(attach) * inverse(bind(attach)) * bind(parent); root motion unchanged"}


def signatures(animations, candidate=False):
    result = Counter()
    for a in animations:
        for event in a["events"]:
            event = copy.deepcopy(event)
            if candidate and a["id"] == CLIP and event["type"] == 2 and event["params"]["Behavior Judge ID"] == str(JUDGE):
                event["params"].update({"Dummy Poly ID": str(DUMMY), "Attachment Type": "1"})
            result[a["id"], json.dumps(event, sort_keys=True)] += 1
    return result


def validate_interval(mesh, skeleton, clip, config):
    import render_pose
    binds = [np.array(b).reshape(4, 4).T for b in mesh["bind"]]
    source = next(d for d in mesh["dummies"] if d["id"] == 10)
    results = []
    for time in np.linspace(2.5, 2.6, 7):
        pose = render_pose.pose(skeleton, clip, time / clip["spline"]["frameDuration"])
        def frame(d):
            return pose[mesh["nodes"][d["attach"]]] @ np.linalg.inv(binds[d["attach"]]) @ binds[d["parent"]]
        old, new = frame(source), frame(config)
        fwd = new[:3, :3] @ config["forward"]
        angle = float(np.degrees(np.arccos(np.clip(-fwd[2] / np.linalg.norm(fwd), -1, 1))))
        assert angle < 5, "Candidate turned away during release"
        error = np.linalg.norm((new @ [*config["position"], 1])[:3] - (old @ [*source["position"], 1])[:3])
        assert error < 1e-6, "Release point detached from source staff tip"
        results.append({"time_s": float(time), "staff_tip_error_m": float(error),
                        "forward": fwd.tolist(), "degrees_from_actor_forward": angle})
    return results


def stage(output):
    output = output.resolve()
    output.relative_to(ROOT / "extracted/ds3")
    output.mkdir(parents=True, exist_ok=True)
    src = ROOT / "extracted/ds3/src/c2180"
    live_model = ROOT / "mod/chr/c6329.chrbnd.dcx"
    live_tae = ROOT / "mod/chr/c6329.anibnd.dcx"
    live_div = ROOT / "mod/chr/c6329_div00.anibnd.dcx"
    spec = ROOT / "extracted/sekiro/roster_specs/c6329.json"
    watched = [live_model, live_tae, live_div, spec, ROOT / "mod/regulation.bin", ROOT / "bin/NightreignBossLab.dll"]
    hashes = {p.relative_to(ROOT).as_posix(): sha(p) for p in watched}
    # Use the exact installed animation; fail rather than measure a stale export.
    nr("binder-get", live_div, 1000000000 + CLIP, output / "installed_cast.hkx")
    assert sha(output / "installed_cast.hkx") == sha(src / "nr_animations_c6329/a002_003000.hkx")
    nr("flver-mesh-dump", live_model, output / "before_mesh.json")
    mesh = read(output / "before_mesh.json")
    skeleton, clip = read(src / "export/skeleton.json"), read(src / "export/clips/2003000.json")
    config, frame = release_frame(mesh, skeleton, clip)
    interval = validate_interval(mesh, skeleton, clip, config)
    write(output / "dummy.json", config)
    nr("flver-launch-dummy", live_model, output / "dummy.json", output / live_model.name)
    nr("flver-mesh-dump", output / live_model.name, output / "after_mesh.json")
    after_mesh = read(output / "after_mesh.json")
    added = [d for d in after_mesh["dummies"] if d["id"] == DUMMY]
    assert len(added) == 1
    after_mesh["dummies"] = [d for d in after_mesh["dummies"] if d["id"] != DUMMY]
    assert mesh == after_mesh, "Original model content changed"
    # Reuse the converter's real native suffix, not invented TAE bytes.
    builds = sorted((ROOT / "extracted/ds3/build").glob("c6329-*/donor/c4350.anibnd.dcx.unpacked/c4350.tae"))
    template = builds[-1]
    cfg = {"template_animation": 3024, "template_judge": 301, "source_layout": "SDT",
           "force_enable": True, "replace_existing": True, "attach_type": 1,
           "release_dummy": {str(JUDGE): DUMMY}, "animations": {str(CLIP): [JUDGE]}}
    write(output / "projectile_events.json", cfg)
    shutil.copy2(live_tae, output / live_tae.name)
    nr("tae-dump", live_tae, "NR", "--json", output / "before_tae.json")
    nr("tae-projectiles", src / "files/c2180.anibnd.dcx", template, output / "projectile_events.json",
       output / live_tae.name, output / "conversion.json")
    nr("tae-dump", output / live_tae.name, "NR", "--json", output / "after_tae.json")
    before, after = read(output / "before_tae.json"), read(output / "after_tae.json")
    assert signatures(before, True) == signatures(after), "Unrelated event changed"
    assert [(a["id"], a["file"], a["header"]) for a in before] == [(a["id"], a["file"], a["header"]) for a in after]
    rows = read(spec)["rows"]
    bullet = next(r for r in rows if r["param"] == "Bullet" and r["id"] == 1202180110)
    behavior = next(r for r in rows if r["param"] == "BehaviorParam" and r["id"] == 263291110)
    assert behavior["set"]["refId"] == bullet["id"] and behavior["set"]["refType"] == 1
    assert all(sha(ROOT / name) == digest for name, digest in hashes.items()), "Live inputs changed; restage"
    import bullet_chain_audit
    inventory = bullet_chain_audit.launch_aim_rows()
    write(output / "launch_aim_inventory.json", inventory)
    source_tae = read(src / "tae.json")
    source_twist = [e for a in source_tae if a["id"] == CLIP for e in a["events"] if e["type"] == 700]
    assert source_twist and not any(e["type"] == 700 for a in before if a["id"] == CLIP for e in a["events"])
    audit = {"status": "CANDIDATE_RUNTIME_PENDING", "frame": frame, "release_interval": interval,
             "source_twist_missing_from_installed_tae": source_twist,
             "launch_aim_inventory": {"rows": len(inventory), "models": sorted({r["model"] for r in inventory}),
                                      "changed_rows": 0, "reason": "No general axis or Bullet field fault established"},
             "only_model_change": "Append dummy 9410; original dummy 10 and all source content retained",
             "only_tae_change": "2003000 judge 110: dummy 10 -> 9410; attachment 0 -> 1",
             "prerequisite_sha256": {p.relative_to(ROOT).as_posix(): hashes[p.relative_to(ROOT).as_posix()]
                                     for p in [live_model, live_tae, live_div]},
             "staged_sha256": {p.name: sha(output / p.name) for p in [live_model, live_tae]},
             "watched_sha256": hashes, "bullet": bullet, "behavior": behavior,
             "limits": ["Does not prove the native projectile's measured direction or target acquisition.",
                        "Source twist event 700 is dropped; reference graph and native target are not reproduced.",
                        "Working Sage also uses attachment 0: no general DS3 attachment remap established.",
                        "No general field/axis fault established for the 50-row inventory; other models and Judicator unchanged."]}
    write(output / "audit.json", audit)
    (output / "install.ps1").write_text(INSTALLER.replace("@REPO_RELATIVE@", os.path.relpath(ROOT, output)), encoding="utf-8")
    print(f"Staged {output}; original muzzle preserved; source-forward error {frame['source_forward_degrees_from_actor']:.2f} deg")


INSTALLER = """$ErrorActionPreference = 'Stop'
if (Get-Process -Name nightreign -ErrorAction SilentlyContinue) { throw 'Close Nightreign first' }
$patchDir = $PSScriptRoot
$repoDir = (Resolve-Path -LiteralPath (Join-Path $patchDir '@REPO_RELATIVE@')).Path
$audit = Get-Content -Raw -LiteralPath (Join-Path $patchDir 'audit.json') | ConvertFrom-Json
foreach ($item in $audit.prerequisite_sha256.PSObject.Properties) {
    if ((Get-FileHash -LiteralPath (Join-Path $repoDir $item.Name)).Hash -ne $item.Value) { throw "Changed prerequisite: $($item.Name); restage" }
}
foreach ($item in $audit.staged_sha256.PSObject.Properties) {
    if ((Get-FileHash -LiteralPath (Join-Path $patchDir $item.Name)).Hash -ne $item.Value) { throw "Staged hash mismatch: $($item.Name)" }
}
$backupDir = Join-Path $patchDir ('before_install_' + (Get-Date -Format 'yyyyMMdd-HHmmss-fff'))
New-Item -ItemType Directory -Path $backupDir | Out-Null
foreach ($item in $audit.staged_sha256.PSObject.Properties) {
    Copy-Item -LiteralPath (Join-Path $repoDir ('mod/chr/' + $item.Name)) -Destination (Join-Path $backupDir $item.Name)
}
if (Get-Process -Name nightreign -ErrorAction SilentlyContinue) { throw 'Close Nightreign first' }
foreach ($item in $audit.staged_sha256.PSObject.Properties) {
    $targetFile = Join-Path $repoDir ('mod/chr/' + $item.Name)
    Copy-Item -LiteralPath (Join-Path $patchDir $item.Name) -Destination $targetFile
    if ((Get-FileHash -LiteralPath $targetFile).Hash -ne $item.Value) { throw 'Installed hash mismatch' }
}
Write-Output 'Installed Man-Grub projectile launch candidate; runtime verification pending. No regulation rebuild needed.'
"""


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / "extracted/ds3/man_grub_launch_20261213/patch")
    stage(parser.parse_args().output)
