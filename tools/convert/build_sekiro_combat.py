"""Stage Ogre's first original ordinary-combat subset without changing installed assets.

Completion gate remains closed. Grabs, full reactions and original physics/audio/VFX
are mandatory remaining work. Existing regulation is the base, never vanilla.
"""
from datetime import datetime
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / "extracted/sekiro/c5020"
FOLDER = ROOT / "bosses/Sekiro/ChainedOgre"
TOOL = ROOT / "tools/NrTool/bin/out/NrTool.exe"


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    work = ROOT / "extracted/sekiro/build" / datetime.now().strftime("combat-c5020-%Y%m%d-%H%M%S")
    work.mkdir(parents=True)
    base = ROOT / "mod/regulation.bin"
    base_hash = digest(base)
    report = {"status": "BUILDING", "character": "sekiro.chained_ogre", "base_sha256": base_hash,
              "limitations": ["ordinary attacks only; grabs not implemented", "temporary native ragdoll/hurtboxes",
                              "reactions/sounds/VFX and multiple-complete-fight validation pending"], "steps": []}

    def run(*args):
        result = subprocess.run(list(map(str, args)), cwd=ROOT, capture_output=True, encoding="utf-8", errors="replace")
        log = f"{len(report['steps']):02}.log"
        (work / log).write_text(result.stdout + result.stderr, encoding="utf-8")
        report["steps"].append({"command": list(map(str, args)), "exit": result.returncode, "log": log})
        if result.returncode:
            raise RuntimeError(f"{log}: {(result.stdout + result.stderr)[-1200:]}")
        print("OK", log, args[1], flush=True)

    def nr(*args):
        run(TOOL, *args)

    try:
        run(sys.executable, ROOT / "tools/convert/sekiro_params_spec.py")
        nr("param-append", SOURCE / "combat/ordinary_spec.json", base, work / "regulation.bin", work / "preservation.json")
        donor = work / "donor"
        nr("extract", "/chr/c4600.anibnd.dcx", donor)
        package = work / "package"
        nr("clone-beh", "c4600", "c5020", package)
        chrdir = package / "chr"
        anibnd = chrdir / "c5020.anibnd.dcx"
        shutil.copy2(ROOT / "mod/chr/c5020.anibnd.dcx", anibnd)
        skeleton = work / "skeleton.hkx"
        nr("binder-get", anibnd, 4000000, skeleton)
        beh = chrdir / "c5020.behbnd.dcx"
        nr("nr-rig-retarget", beh, donor / "c4600.anibnd.dcx.unpacked/skeleton.hkx", skeleton, "-", work / "rig.json")
        nr("nr-graph-remap", beh, FOLDER / "combat_graph_map.json", SOURCE / "nr_animations", work / "graph.json")
        # SDT event1's first three int32 fields match the reviewed native attack
        # fields. Use the existing native-template adapter only for these fields
        # and parameterless blend; no guessed Sekiro state/throw/SFX events.
        eventmap = work / "eventmap.json"
        eventmap.write_text(json.dumps({"events": {
            "1": {"to": 1, "meaning": "reviewed first12-byte attack behavior fields"},
            "16": {"to": 16, "meaning": "parameterless blend"}}}))
        nr("nr-tae", SOURCE / "animations/c5020.anibnd.dcx", donor / "c4600.anibnd.dcx.unpacked/c4600.tae",
           eventmap, "c5020", anibnd, work / "tae.json")
        requests = json.loads((work / "anim_requests.json").read_text())
        animations = json.loads((FOLDER / "animations.json").read_text())
        for animation in animations["animations"]:
            animation["request"] = requests.get(str(animation["id"]), -1)
        ai = json.loads((FOLDER / "ai_prototype.json").read_text())
        required = {ai[k] for k in ("idle", "death", "walk", "run")}
        required.update(ai["turn"].values())
        required.update(v["animation"] for v in ai["attacks"].values())
        required.update(ai["reposition"][k] for k in ("step_back", "strafe_left", "strafe_right", "leave"))
        absent = sorted(i for i in required if str(i) not in requests)
        if absent:
            raise ValueError(f"Required original clips have no request slot: {absent}")
        (work / "animations.json").write_text(json.dumps(animations, indent=2))
        definition = json.loads((FOLDER / "boss.json").read_text())
        definition.update(status="COMBAT_PROTOTYPE_PENDING_TEST", health_bar_name="Chained Ogre (prototype)",
                          controller={"type": "import-table", "config": "ai_prototype.json"})
        definition["spawn"].update(npc_param=50200000, think_param=50200000)
        definition["notes"] = "Original released stance/movement and ordinary attacks staged. Grabs, reactions, original physics, audio/VFX and full fight verification pending. NOT COMPLETE."
        (work / "boss.json").write_text(json.dumps(definition, indent=2))
        if digest(base) != base_hash:
            raise ValueError("Installed base regulation changed during staging; do not install this build")
        report.update(status="STAGED_PENDING_INSTALL_AND_GAMEPLAY", required_clips=len(required))
    except Exception as error:
        report.update(status="FAILED", error=str(error))
        raise
    finally:
        (work / "build_report.json").write_text(json.dumps(report, indent=2))
        print(work, report["status"], flush=True)


if __name__ == "__main__":
    main()
