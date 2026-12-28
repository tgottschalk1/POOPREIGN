"""Stage Ogre-only paired-grab prototype; no installation or completion claim.

Reuses reviewed extraction/conversion and retains current installed regulation.
Player assets are append-only staged copies. Full lifecycle still needs testing.
"""
from datetime import datetime
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
from sekiro_remaining_combat_params import build_rows

ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / "extracted/sekiro/c5020"
FOLDER = ROOT / "bosses/Sekiro/ChainedOgre"
TOOL = ROOT / "tools/NrTool/bin/out/NrTool.exe"


def main():
    work = ROOT / "extracted/sekiro/build" / datetime.now().strftime("grabs-c5020-%Y%m%d-%H%M%S")
    work.mkdir(parents=True)
    report = {"status": "BUILDING", "steps": [], "limitations": [
        "prototype native receiver protocol; original release timing not yet certified",
        "lethal/dead/hold receiver states untested", "no complete paired gameplay validation"]}

    def run(*args):
        completed = subprocess.run([str(TOOL), *map(str, args)], cwd=ROOT, capture_output=True,
                                   encoding="utf-8", errors="replace")
        log = f"{len(report['steps']):02}.log"
        (work / log).write_text(completed.stdout + completed.stderr, encoding="utf-8")
        report["steps"].append({"command": list(map(str, args)), "exit": completed.returncode, "log": log})
        if completed.returncode:
            raise RuntimeError(f"{log}: {(completed.stdout + completed.stderr)[-1200:]}")
        print("OK", args[0], flush=True)

    try:
        base = ROOT / "mod/regulation.bin"
        fingerprint = hashlib.sha256(base.read_bytes()).hexdigest()
        spec = json.loads((SOURCE / "combat/grab_spec.json").read_text())
        spec["rows"].extend(build_rows())
        (work / "complete_melee_spec.json").write_text(json.dumps(spec, indent=2))
        run("param-append", work / "complete_melee_spec.json", base, work / "regulation.bin", work / "param_preservation.json")
        player = work / "player"
        player.mkdir()
        run("nr-append-anims", SOURCE / "native_player/c0000_a00_hi.anibnd.dcx",
            SOURCE / "player_grabs/nr_animations_protocol_v3", player / "c0000_a00_hi.anibnd.dcx", work / "player_bank.json")
        run("nr-receiver-graph", SOURCE / "native_player/c0000.behbnd.dcx.unpacked/7000500_c0000.hkx",
            player / "receiver.hkx", work / "player_graph.json")
        run("nr-receiver-tae", SOURCE / "native_player/c0000.anibnd.dcx.unpacked/a00.tae",
            SOURCE / "player_grabs/export_protocol_v3", player / "a00.tae", work / "player_tae.json")
        for filename in ("c0000.anibnd.dcx", "c0000.behbnd.dcx"):
            installed = ROOT / "mod/chr" / filename
            # Fail rather than discard any player patch discovered since audit.
            original = SOURCE / "native_player" / filename
            if installed.exists() and hashlib.sha256(installed.read_bytes()).digest() != hashlib.sha256(original.read_bytes()).digest():
                raise ValueError(f"Existing modified player archive must be audited before extension: {filename}")
            shutil.copy2(original, player / filename)
        run("binder-replace", player / "c0000.anibnd.dcx", 5000000, player / "a00.tae")
        run("binder-replace", player / "c0000.behbnd.dcx", 7000500, player / "receiver.hkx")
        donor = work / "donor"
        run("extract", "/chr/c4630.anibnd.dcx", donor)
        package = work / "package"
        run("clone-beh", "c4630", "c5020", package)
        chrdir = package / "chr"
        main = chrdir / "c5020.anibnd.dcx"
        shutil.copy2(ROOT / "mod/chr/c5020.anibnd.dcx", main)
        run("binder-get", main, 4000000, work / "skeleton.hkx")
        behavior = chrdir / "c5020.behbnd.dcx"
        run("nr-rig-retarget", behavior, donor / "c4630.anibnd.dcx.unpacked/skeleton.hkx",
            work / "skeleton.hkx", "-", work / "rig.json")
        run("nr-owner-grab-graph", behavior, work / "owner_capabilities.json")
        graph = json.loads((FOLDER / "combat_graph_map.json").read_text())
        for family in (4100, 4101, 4110, 4111):
            graph["roles"][str(family)] = {"to": 100000000 + family, "state_id": family, "native_only": True, "role": "original paired owner"}
        for base_family in (4100, 4110):
            graph["roles"][str(base_family+2)] = {"to": 100000000+base_family+1, "state_id": base_family+2, "native_only": True, "role": "paired release recovery"}
            graph["roles"][str(base_family+3)] = {"to": 100000000+base_family, "state_id": base_family+3, "native_only": True, "pose_at": 0, "role": "paired source hold pose"}
        for role in range(5010, 5014):
            graph["roles"][str(role)] = {"to": 100005400 + role - 5010, "role": "original default turn"}
        graph["roles"]["8700"] = {"to": 100008300, "state_id": 8700, "role": "original posture collapse"}
        graph["request_priority"] += [100003016, 100003017, 100008200, 100008300, 100008301, 100008900]
        (work / "graph_map.json").write_text(json.dumps(graph, indent=2))
        run("nr-graph-remap", behavior, work / "graph_map.json", SOURCE / "nr_animations", work / "graph.json")
        requests = json.loads((work / "anim_requests.json").read_text())
        missing = [clip for clip in graph["request_priority"] if str(clip) not in requests]
        if missing:
            raise ValueError(f"Required combat/reaction clips lack request slots: {missing}")
        eventmap = {"events": {"0": {"to": 0, "jump_table_ids": {"7": "disable turning", "24": "super armor", "28": "disable foot IK", "51": "disable falling"}},
            "1": {"to": 1}, "16": {"to": 16}, "304": {
            "to": 304, "native_template": str(SOURCE / "native_grab/c4630.anibnd.dcx"),
            "copy_ranges": [[4, 4]], "meaning": "source behavior judge; native throw flags/index retained pending gameplay"}}}
        eventmap["aliases"] = {str(family): 100000000 + family for family in (4100, 4101, 4110, 4111)}
        for base_family in (4100,4110):
            eventmap["aliases"].update({str(base_family+2):100000000+base_family+1,str(base_family+3):100000000+base_family})
        eventmap["aliases"]["8700"] = 100008300
        (work / "eventmap.json").write_text(json.dumps(eventmap))
        run("nr-tae", SOURCE / "animations/c5020.anibnd.dcx", donor / "c4630.anibnd.dcx.unpacked/c4630.tae",
            work / "eventmap.json", "c5020", main, work / "owner_tae.json")
        converted = json.loads((work / "owner_tae.json").read_text())["counts"]
        if converted.get("converted type 304 -> 304") != 2:
            raise ValueError("Original Ogre paired damage events were not both converted")
        if hashlib.sha256(base.read_bytes()).hexdigest() != fingerprint:
            raise ValueError("Installed regulation changed during staging")
        report.update(status="STAGED_NOT_INSTALLED", base_sha256=fingerprint)
    except Exception as error:
        report.update(status="FAILED", error=str(error))
        raise
    finally:
        (work / "build_report.json").write_text(json.dumps(report, indent=2))
        print(work, report["status"], flush=True)


if __name__ == "__main__":
    main()
