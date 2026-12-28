"""Build/install the sole authorized Sekiro prototype's original asset preview.

Chained Ogre ONLY. Original model/material defaults/textures/skeleton/animations;
native retargeted physics is explicitly provisional. No combat/AI certification.
Does not rebuild or write regulation.bin, DS1 assets, or source game files.
"""
import argparse
from datetime import datetime
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
TOOL = ROOT / "tools/NrTool/bin/out/NrTool.exe"
SOURCE = ROOT / "extracted/sekiro/c5020"
FOLDER = ROOT / "bosses/Sekiro/ChainedOgre"


def main(install):
    work = ROOT / "extracted/sekiro/build" / datetime.now().strftime("c5020-%Y%m%d-%H%M%S")
    work.mkdir(parents=True)
    report = {"character": "sekiro.chained_ogre", "status": "BUILDING", "steps": [], "limitations": [
        "Noncombat model/animation preview only", "Native provisional physics; original source physics/cloth conversion pending",
        "Source materials adapted to basic native shader; SSS/fur/blend incomplete", "Attacks, damage, grabs, AI, sounds and VFX not implemented"]}

    def run(*args):
        result = subprocess.run([str(a) for a in args], cwd=ROOT, capture_output=True, encoding="utf-8", errors="replace")
        log = f"{len(report['steps']):02}.log"
        (work / log).write_text(result.stdout + result.stderr, encoding="utf-8")
        report["steps"].append({"command": list(map(str, args)), "exit": result.returncode, "log": log})
        if result.returncode:
            raise RuntimeError(f"{log}: {(result.stdout + result.stderr)[-1400:]}")
        print("OK", log, args[1], flush=True)
        return result.stdout

    def nr(*args): return run(TOOL, *args)

    try:
        # Confirm absence in native archives before staging the new character ID.
        if nr("list", r"^/chr/c5020").strip() != "0 file(s)":
            raise ValueError("c5020 collides with native Nightreign assets")
        donor = work / "donor"
        for name in ("c4600.chrbnd", "c4600.anibnd", "c4600_div00.anibnd"):
            nr("extract", f"/chr/{name}.dcx", donor)
        dchr = donor / "c4600.chrbnd.dcx.unpacked"
        danim = donor / "c4600.anibnd.dcx.unpacked"
        stage = work / "package"
        nr("clone-chr", "c4600", "c5020", stage)
        chrbnd = stage / "chr/c5020.chrbnd.dcx"
        anibnd = stage / "chr/c5020.anibnd.dcx"
        behbnd = stage / "chr/c5020.behbnd.dcx"
        nr("sekiro-model", SOURCE / "model/c5020.chrbnd.dcx", SOURCE / "textures/c5020.texbnd.dcx",
           ROOT / "extracted/sekiro/materials/allmaterialbnd.mtdbnd.dcx", donor / "c4600.chrbnd.dcx", work, "c5020",
           SOURCE / "export/skeleton.json", ROOT / "extracted/sekiro/common_textures/common_body.tpf.dcx")
        nr("nr-skeleton", danim / "skeleton.hkx", SOURCE / "export/skeleton.json", "c5020", work / "skeleton.hkx")
        nr("nr-physics-preview", dchr / "c4600.hkx", work / "skeleton.hkx", work / "physics.hkx", work / "physics_preview.json")
        run(sys.executable, ROOT / "tools/convert/hk_fix_relarrays.py", work / "physics.hkx", work / "physics_fixed.hkx", dchr / "c4600.hkx")
        nr("binder-replace", chrbnd, 200, work / "c5020.flver")
        nr("binder-set", chrbnd, 300, "c5020.hkx", work / "physics_fixed.hkx")
        nr("binder-remove", chrbnd, 700, 1200)
        nr("binder-replace", anibnd, 4000000, work / "skeleton.hkx")
        nr("binder-remove", anibnd, 6300000, 6300001, 6300002, 6300003)
        nr("pack-anims", donor / "c4600_div00.anibnd.dcx", danim / "c4600_div00.blf", anibnd,
           SOURCE / "nr_animations", "c5020", stage / "chr")
        # No raw Sekiro combat/state/SFX events are copied into Nightreign.
        empty = work / "preview_events.json"
        empty.write_text(json.dumps({"events": {}}))
        nr("nr-tae", SOURCE / "animations/c5020.anibnd.dcx", danim / "c4600.tae", empty,
           "c5020", anibnd, work / "tae_preview.json")
        nr("nr-rig-retarget", behbnd, danim / "skeleton.hkx", work / "skeleton.hkx", "-", work / "rig.json")
        nr("nr-graph-remap", behbnd, FOLDER / "graph_map.json", SOURCE / "nr_animations", work / "graph.json")
        for lod in ("h", "l"):
            shutil.copy2(work / f"c5020_{lod}.texbnd.dcx", stage / "chr")
        requests = json.loads((work / "anim_requests.json").read_text())
        manifest = json.loads((SOURCE / "export/clips/manifest.json").read_text())
        animations = [{"id": c["anim_id"], "name": "original Sekiro animation " + c["nr_name"],
                       "duration": c["duration"], "loop": c["anim_id"] == 0, "source": c["source_entry"],
                       "request": requests.get(str(c["anim_id"]), -1)} for c in manifest["clips"]]
        report["animations"] = {"original_converted": len(animations), "requestable": len(requests)}
        report["status"] = "PREVIEW_PACKAGE_BUILT"
        report["assets"] = [{"path": str(p.relative_to(stage)), "sha256": hashlib.sha256(p.read_bytes()).hexdigest()}
                            for p in sorted((stage / "chr").glob("c5020*"))]
        if install:
            backup = ROOT / "backups/sekiro_preview" / work.name
            backup.mkdir(parents=True)
            for entry in report["assets"]:
                src = stage / entry["path"]
                dst = ROOT / "mod" / entry["path"]
                dst.parent.mkdir(parents=True, exist_ok=True)
                if dst.exists(): shutil.copy2(dst, backup / dst.name)
                shutil.copy2(src, dst)
                if hashlib.sha256(dst.read_bytes()).hexdigest() != entry["sha256"]:
                    raise ValueError("Installed asset differs: " + str(dst))
            (FOLDER / "animations.json").write_text(json.dumps({"animations": animations}, indent=2))
            definition = json.loads((FOLDER / "boss.json").read_text())
            definition["status"] = "MODEL_ANIMATION_PREVIEW"
            definition["spawnable"] = True
            (FOLDER / "boss.json").write_text(json.dumps(definition, indent=2))
            p = ROOT / "data/enemies.json"; catalog = json.loads(p.read_text())
            entry = next(e for e in catalog["entries"] if e["id"] == report["character"])
            entry.update(status="MODEL_ANIMATION_PREVIEW", spawnable=True)
            p.write_text(json.dumps(catalog, indent=2))
            report["status"] = "PREVIEW_INSTALLED_PENDING_GAMEPLAY"
    except Exception as ex:
        report.update(status="FAILED", error=str(ex))
        raise
    finally:
        (work / "build_report.json").write_text(json.dumps(report, indent=2))
        print(work, report["status"], flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--install", action="store_true")
    args = parser.parse_args()
    main(args.install)
