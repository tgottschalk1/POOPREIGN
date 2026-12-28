"""Boss Lab test arenas: warp the player into a Nightlord arena (owner request 2026-10-26: the Sparring Grounds are
too small, bosses got stuck).

    tools/.venv/Scripts/python.exe tools/lab/install_lab_warps.py [--install]

Builds mod/event/common.emevd.dcx = the native common.emevd plus one event per arena (NrTool nr-lab-warp): the Boss Lab
applies the arena's trigger SpEffect (data/lab_regulation_rows.json, installed with the regulation) and the event runs
WarpToMap(area, block, 0, 0, default start). Arena maps (tools/NrTool nr-msb-summary, extracted/nightreign/arenas):
m13_00 = an autumn chapel area (not a Nightlord arena), m16_00 = a very large open field (only inert placeholders: the
recommended test arena), m18_00 = Heolstor's arena (c7580, the native Nightlord is live there), m16_10 = Traitorous
Straghess's arena (c7610, live and hostile: seen attacking in the 2026-10-26 test). The Roundtable warp is the same instruction every native return-to-hold event uses.
The the base build addon does not use this program's output: encounters_stream.py puts the same events (WARPS, QUIET below) into
the base build common.emevd. Never install while nightreign.exe runs.
"""
import argparse
import json
from pathlib import Path
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
TOOL = ROOT / "tools/NrTool/bin/out/NrTool.exe"
NATIVE = ROOT / "extracted/nightreign/native_encounters/event/common.emevd.dcx"
OUT = ROOT / "extracted/lab/common.emevd.dcx"
TARGET = ROOT / "mod/event/common.emevd.dcx"
LAB_FLAG = 7599  # on while the player is in a lab arena: the arena maps' fight music stays off (nr-lab-quiet)
WARPS = [  # event id, trigger SpEffect, map area / block, name (also in src/lab/lab.cpp kLabArenas)
    {"event": 9990100, "speffect": 66990100, "area": 13, "block": 0, "name": "chapel_m13", "lab_flag": LAB_FLAG, "flag_on": True},
    {"event": 9990110, "speffect": 66990110, "area": 16, "block": 0, "name": "large_field_m16", "lab_flag": LAB_FLAG, "flag_on": True},
    {"event": 9990120, "speffect": 66990120, "area": 18, "block": 0, "name": "heolstor_m18", "lab_flag": LAB_FLAG, "flag_on": True},
    {"event": 9990130, "speffect": 66990130, "area": 16, "block": 10, "name": "straghess_m16_10", "lab_flag": LAB_FLAG, "flag_on": True},
    {"event": 9990190, "speffect": 66990190, "area": 10, "block": 0, "name": "roundtable", "lab_flag": LAB_FLAG, "flag_on": False},
]
# Addon only (tools/streams/encounters_stream.py award_events): back in the Hold the flag goes off, whichever way the
# player came back.
CLEARS = [{"event": 9990191, "flag": LAB_FLAG, "area": 10, "block": 0}]
AWARD_EVENT, AWARD_SPEFFECT = 9990500, 66990500  # + index in data/weapons/er_weapons.json
# Arena maps whose fight music is quiet while LAB_FLAG is on (owner 2026-10-26: no Night Aspect music when testing);
# with the flag off (every real expedition) they are unchanged. map, wrapper event id base
QUIET = [("m16_00_00_00", 16009900), ("m16_10_00_00", 16109900), ("m16_11_00_00", 16119900), ("m18_00_00_00", 18009900)]


def game_running():
    out = subprocess.run(["tasklist", "/FI", "IMAGENAME eq nightreign.exe"], capture_output=True, text=True).stdout
    return "nightreign.exe" in out.lower()


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--install", action="store_true")
    a = p.parse_args()
    OUT.parent.mkdir(parents=True, exist_ok=True)
    spec = OUT.parent / "lab_warps.json"
    # Imported weapons (data/weapons/er_weapons.json): `speffect <trigger>` in the Boss Lab hands the weapon over
    # through its item lot (tools/weapons/er_weapons.py writes the lot and trigger rows into the regulation).
    weapons = json.loads((ROOT / "data/weapons/er_weapons.json").read_text(encoding="utf-8"))["weapons"]
    awards = [{"event": AWARD_EVENT + i, "speffect": AWARD_SPEFFECT + i, "lot": w["id"], "name": w["key"]}
              for i, w in enumerate(weapons)]
    # MHW weapons: the Great Sword + every generic one with a weapon row (data/weapons/mhw_<key>.json)
    for path in sorted((ROOT / "data/weapons").glob("mhw_*.json")):
        mhw = json.loads(path.read_text(encoding="utf-8")).get("weapon", {})
        if mhw.get("award_event") and mhw.get("trigger") and mhw.get("id"):
            awards.append({"event": mhw["award_event"], "speffect": mhw["trigger"], "lot": mhw["id"], "name": path.stem})
    variants = ROOT / "data/weapons/variants.json"  # further MHW weapons on the same movesets (tools/weapons/mhw_variants.py)
    if variants.exists():
        awards += [{"event": v["award_event"], "speffect": v["trigger"], "lot": v["id"], "name": v["key"]}
                   for v in json.loads(variants.read_text(encoding="utf-8"))["weapons"]]
    spec.write_text(json.dumps({"warps": WARPS, "awards": awards}, indent=1))
    r = subprocess.run([str(TOOL), "nr-lab-warp", str(NATIVE), str(spec), str(OUT)], capture_output=True, text=True)
    print(r.stdout.strip(), r.stderr.strip()[-800:])
    if r.returncode:
        sys.exit(r.returncode)
    quiet = []
    for name, base in QUIET:
        out = OUT.parent / f"{name}.emevd.dcx"
        r = subprocess.run([str(TOOL), "nr-lab-quiet", str(NATIVE.parent / f"{name}.emevd.dcx"), str(NATIVE.parent / "common_func.emevd.dcx"),
                            str(LAB_FLAG), str(base), str(out)], capture_output=True, text=True)
        print(r.stdout.strip(), r.stderr.strip()[-800:])
        if r.returncode:
            sys.exit(r.returncode)
        quiet.append(out)
    if a.install:
        if game_running():
            sys.exit("Close Nightreign before installing")
        if TARGET.exists():
            shutil.copy2(TARGET, ROOT / "backups" / "common.emevd.dcx.before_lab_warps")
        TARGET.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(OUT, TARGET)
        print("installed", TARGET)
        for out in quiet:
            shutil.copy2(out, TARGET.parent / out.name)
            print("installed", TARGET.parent / out.name)


if __name__ == "__main__":
    main()
