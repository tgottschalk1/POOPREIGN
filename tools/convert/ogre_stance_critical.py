"""Give the installed Chained Ogre the native stance-break critical protocol (no ordinary backstab).

    tools/.venv/Scripts/python.exe tools/convert/ogre_stance_critical.py [--install]

Copies the Troll's (c4600) 8700 stance-break protocol events (Jump Table + Add SpEffect, incl. SpEffect 36 window)
onto the original Ogre posture-break clip 100008300, retimed to its length (7.17 s vs 12.83 s), using the existing
tae-native-states readback-verified tool. The param side is bosses/Sekiro/ChainedOgre/regulation_amendments.json,
applied by build_sekiro_regulation.py. Backs up mod/chr/c5020.anibnd.dcx; refuses while Nightreign runs.
"""
import argparse
from datetime import datetime
import json
import os
from pathlib import Path
import shutil
import subprocess

ROOT = Path(__file__).resolve().parents[2]
TOOL = ROOT / "tools/NrTool/bin/out/NrTool.exe"
ENV = {**os.environ, "MSYS_NO_PATHCONV": "1"}


def main(install):
    work = ROOT / "extracted/sekiro/build" / f"ogre-stance-{datetime.now():%Y%m%d-%H%M%S}"
    work.mkdir(parents=True)
    run = lambda *a: subprocess.run([str(TOOL), *map(str, a)], cwd=ROOT, env=ENV, check=True, capture_output=True, text=True).stdout
    run("extract", "/chr/c4600.anibnd.dcx", work / "donor")
    donor_tae = work / "donor/c4600.anibnd.dcx.unpacked/c4600.tae"
    clip = json.loads((ROOT / "bosses/Sekiro/ChainedOgre/animations.json").read_text())["animations"]
    duration = next(a["duration"] for a in clip if a["id"] == 100008300)
    config = {"states": [{"animation": 100008300, "native_animation": 8700, "time_scale": round(duration / 12.833, 4), "event_types": [0, 67]}]}
    (work / "states.json").write_text(json.dumps(config, indent=2))
    staged = work / "c5020.anibnd.dcx"
    shutil.copy2(ROOT / "mod/chr/c5020.anibnd.dcx", staged)
    print(run("tae-native-states", staged, donor_tae, work / "states.json", work / "report.json").strip())
    if install:
        if "nightreign.exe" in subprocess.check_output(["tasklist", "/FI", "IMAGENAME eq nightreign.exe", "/FO", "CSV"], text=True).lower():
            raise RuntimeError("Close Nightreign first")
        backup = ROOT / "backups/sekiro_ogre_stance" / work.name
        backup.mkdir(parents=True)
        shutil.copy2(ROOT / "mod/chr/c5020.anibnd.dcx", backup / "c5020.anibnd.dcx")
        shutil.copy2(staged, ROOT / "mod/chr/c5020.anibnd.dcx")
        print("installed; backup", backup)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--install", action="store_true")
    main(p.parse_args().install)
