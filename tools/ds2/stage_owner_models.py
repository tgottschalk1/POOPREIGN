"""Stage DS2 weighted-helper repairs from live binders; never writes mod/ or bin/.

Build tools/ds2/ModelStage first (output extracted/ds2/owner_test_20261208/model_tool).
Copies the current character/animation/behavior binders, preserving native death
mist, TAE, projectile events, and request slots. Original NSA channel indices and
animation division binders remain valid because helper bones are appended only.
"""
import argparse
import hashlib
import shutil
import subprocess

from ds2_common import OUT, PY, ROOT, SRC, nrtool, read_json, write_json
from ds2_model_helpers import include_weighted_helpers, require_weighted_coverage

DEST = OUT / "owner_test_20261208/models"


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def stage(cfg):
    dst, source = cfg["dst"], SRC / cfg["chr"]
    work = DEST / dst
    package = work / "package/chr"
    package.mkdir(parents=True, exist_ok=True)
    nrtool("binder-get", ROOT / "mod/chr" / f"{dst}.anibnd.dcx", 4000000, work / "original_skeleton.hkx")
    nrtool("skeleton-export", work / "original_skeleton.hkx", work / "original_skeleton.json")
    actual = read_json(work / "original_skeleton.json")
    skeleton, helpers = include_weighted_helpers(actual, read_json(source / "flver_bind.json"), read_json(source / "mesh_dump.json"))
    if not helpers:
        print(dst, "no missing weighted helpers")
        return None
    # Applying this to a freshly extracted skeleton is safe too; the actual live
    # rig below supplies the stable animation prefix for this incremental repair.
    names = [b["name"] for b in actual["bones"]]
    source_names = [b["name"] for b in read_json(source / "export/skeleton.json")["bones"]]
    common = min(len(names), len(source_names))
    if names[:common] != source_names[:common]:
        raise ValueError(f"{dst}: source export and installed animation rig differ; refusing incremental repair")
    files = []
    for kind in ("chrbnd", "anibnd", "behbnd"):
        live = ROOT / "mod/chr" / f"{dst}.{kind}.dcx"
        staged = package / live.name
        shutil.copy2(live, staged)
        files.append(dict(live=str(live.relative_to(ROOT)), staged=str(staged.relative_to(ROOT)), before_sha256=sha(live)))
    char, anim, behavior = [package / f"{dst}.{kind}.dcx" for kind in ("chrbnd", "anibnd", "behbnd")]
    # Use the installed reference pose for all original bones, not a regenerated
    # approximation. Only missing helpers are taken from the original DS2 FLVER.
    skeleton, helpers = include_weighted_helpers(actual, read_json(source / "flver_bind.json"), read_json(source / "mesh_dump.json"))
    write_json(work / "skeleton.json", skeleton)
    nrtool("nr-skeleton", work / "original_skeleton.hkx", work / "skeleton.json", dst, work / "skeleton.hkx",
           log=work / "skeleton.log")
    nrtool("binder-replace", anim, 4000000, work / "skeleton.hkx")
    nrtool("nr-rig-retarget", behavior, work / "original_skeleton.hkx", work / "skeleton.hkx", "-", work / "rig_report.json",
           log=work / "rig.log")
    tool = OUT / "owner_test_20261208/model_tool/ModelStage.exe"
    result = subprocess.run([str(tool), str(char), str(work / "skeleton.json"), str(work / "model_report.json")],
                            capture_output=True, text=True, cwd=ROOT / "tools/smithbox")
    (work / "model.log").write_text(result.stdout + result.stderr, encoding="utf-8")
    if result.returncode:
        raise RuntimeError(f"{dst}: {result.stdout[-500:]} {result.stderr[-1500:]}")
    # HKLib's physics serializer needs the same native relative-array/type fix
    # as a full DS2 build. A plain HKLib roundtrip is not game-loadable physics.
    nrtool("binder-get", ROOT / "mod/chr" / char.name, 300, work / "original_physics.hkx")
    nrtool("binder-get", char, 300, work / "physics_raw.hkx")
    result = subprocess.run([str(PY), str(ROOT / "tools/ds3/local_logging.py"),
                             str(ROOT / "tools/convert/hk_fix_relarrays.py"), str(work / "physics_raw.hkx"),
                             str(work / "physics_fixed.hkx"), str(work / "original_physics.hkx")],
                            capture_output=True, text=True, cwd=ROOT)
    (work / "physics_fix.log").write_text(result.stdout + result.stderr, encoding="utf-8")
    if result.returncode:
        raise RuntimeError(f"{dst}: physics native-layout repair failed: {result.stderr[-1500:]}")
    nrtool("binder-replace", char, 300, work / "physics_fixed.hkx")
    subprocess.run([str(tool), "--verify", str(ROOT / "mod/chr"), str(package), dst, str(work / "contents_check.json")],
                   check=True, cwd=ROOT / "tools/smithbox", capture_output=True, text=True)
    nrtool("flver-skin-check", char, work / "skeleton.json", work / "skin_check.json", .35, log=work / "skin.log")
    nrtool("flver-mesh-dump", char, work / "mesh.json")
    require_weighted_coverage(skeleton, read_json(work / "mesh.json"))
    nrtool("skeleton-export", work / "skeleton.hkx", work / "skeleton_roundtrip.json")
    check = read_json(work / "skeleton_roundtrip.json")
    if [b["name"] for b in check["bones"]] != [b["name"] for b in skeleton["bones"]]:
        raise ValueError(f"{dst}: staged skeleton names changed")
    if check["bones"][:len(actual["bones"])] != actual["bones"]:
        raise ValueError(f"{dst}: original animation reference pose changed")
    for f in files:
        f["after_sha256"] = sha(ROOT / f["staged"])
        if sha(ROOT / f["live"]) != f["before_sha256"]:
            raise ValueError(f"{dst}: live binder changed during read-only staging")
    report = dict(source=cfg["chr"], dst=dst, status="STAGED_PENDING_GAMEPLAY", helpers=helpers,
                  original_bones=len(names), animation_bones=len(skeleton["bones"]), files=files,
                  limitation="Source helper bind/ancestry restored; DS2 procedural twist and cloth solvers are not ported.")
    write_json(work / "stage_report.json", report)
    print(dst, "appended", len(helpers), "weighted helper/ancestor bones; reference pose and all weighted indices pass", flush=True)
    return report


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--only", help="comma-separated source character ids")
    a = p.parse_args()
    rows = []
    for cfg in read_json(ROOT / "data/ds2_roster.json")["models"]:
        if a.only and cfg["chr"] not in a.only.split(","):
            continue
        row = stage(cfg)
        if row:
            rows.append(row)
    write_json(DEST / ("manifest.json" if not a.only else "selected_manifest.json"), dict(models=rows))
