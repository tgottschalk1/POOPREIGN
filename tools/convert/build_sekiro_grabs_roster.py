"""Paired grabs for every Sekiro roster model (generalized from the Chained Ogre grab pipeline).

    tools/.venv/Scripts/python.exe tools/convert/build_sekiro_grabs_roster.py [--install]

Player side (one shared package, rebuilt from the native originals every time):
  - every source throw (Sekiro ThrowParam AtkChrId = source character) gets a native receiver family F
    (F = grab, F+1 = original death branch, F+2 = frozen dead pose, F+3 = native escape, F+4 = hold);
    the Chained Ogre keeps its verified families 70980/70990 and exports unchanged;
  - original Sekiro player receiver clips (/chr/c0000_<chr>.anibnd a2xx_<D>.hkx, death branch D+1) are
    retargeted to the native player skeleton exactly as sekiro_grab_export.py does for the Ogre;
  - nr-append-anims (c0000_a00_hi), nr-receiver-graph and nr-receiver-tae with the family list.
Owner side and params are applied by build_sekiro_enemy.py from data/sekiro_grabs.json (written here).
Installs refuse while Nightreign runs; previous player archives are backed up.
"""
import argparse
import base64
import copy
from datetime import datetime
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).parent))
from ds1_anim_export import export_animation_data  # noqa: E402
from ds1_skeleton_export import ascii_name  # noqa: E402
from sekiro_anim_export import container  # noqa: E402
from sekiro_havok import HKX, source_types, read_animation  # noqa: E402
from spline_track_subset import subset  # noqa: E402
from sekiro_grab_export import OPTIONAL  # noqa: E402
import build_sekiro_enemy  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
TOOL = ROOT / "tools/NrTool/bin/out/NrTool.exe"
OGRE = ROOT / "extracted/sekiro/c5020"
NATIVE = OGRE / "native_player"
ENV = {**os.environ, "MSYS_NO_PATHCONV": "1"}
OGRE_FAMILIES = {(5020, 600030): 70980, (5020, 600040): 70990}


def run(*args):
    result = subprocess.run([str(a) for a in args], cwd=ROOT, env=ENV, capture_output=True, text=True)
    if result.returncode:
        raise RuntimeError(f"{args[1] if len(args) > 1 else args[0]}: {(result.stdout + result.stderr)[-1500:]}")
    return result.stdout


def throws():
    rows = json.loads((ROOT / "extracted/sekiro/params/all/ThrowParam.json").read_text())["rows"]
    roster = build_sekiro_enemy.roster()
    found = {}
    for key, cfg in roster.items():
        src = cfg.get("source", key)
        for r in rows:
            f = r["fields"]
            if f["AtkChrId"] == int(src[1:]) and f["atkAnimId"] in (4100, 4110) and f["defAnimId"] > 0:
                found.setdefault(key, []).append({"source_row": r["id"], "slot": f["atkAnimId"], "def": f["defAnimId"],
                                                  "chr": int(src[1:]), "fields": f})
    return found


def find_clip(def_anim):
    for binder in sorted((ROOT / "extracted/sekiro").glob("c*/player_grabs/c0000_c*.anibnd.dcx.unpacked")):
        hits = list(binder.glob(f"a*_{def_anim:06d}.hkx"))
        if hits:
            return hits[0], binder
    return None, None


def export_clip(path, binder, destination, names, target, out):
    compendium = HKX.from_path(binder / "c0000.compendium")
    with source_types(compendium):
        ac = container(read_animation(path, compendium))
    payload = export_animation_data(ac.animations[0], ac.bindings[0])
    binding = payload["binding"]["transformTrackToBoneIndices"]
    dropped = [names[b] for b in binding if names[b] not in target]
    if any(name not in OPTIONAL for name in dropped):
        raise ValueError(f"{path.name}: cannot drop original body tracks {dropped}")
    if payload["numberOfFloatTracks"] != 0 or payload["spline"]["maskAndQuantizationSize"] != len(binding) * 4:
        raise ValueError(f"{path.name}: unsupported spline mask/quantization layout")
    keep = [i for i, b in enumerate(binding) if names[b] in target]
    raw, offsets, floats = subset(base64.b64decode(payload["data_b64"]), len(binding), payload["spline_lists"]["blockOffsets"],
                                  payload["spline_lists"]["floatBlockOffsets"], keep)
    payload["data_b64"] = base64.b64encode(raw).decode()
    payload["numberOfTransformTracks"] = len(keep)
    payload["spline"]["maskAndQuantizationSize"] = len(keep) * 4
    payload["spline_lists"].update(blockOffsets=offsets, floatBlockOffsets=floats)
    payload["binding"].update(originalSkeletonName="c0000", transformTrackToBoneIndices=[target[names[binding[i]]] for i in keep])
    payload.update(anim_id=destination, nr_name=f"a000_{destination:06d}", source=path.name)
    (out / f"{destination}.json").write_text(json.dumps(payload))
    return payload


def export_ogre_families(export):
    # c5020 is installed separately and need not occur in throws(). Reserving the
    # IDs alone leaves the player without clips after a clean roster rebuild.
    families = []
    for family in OGRE_FAMILIES.values():
        for i in range(3):
            shutil.copy2(OGRE / f"player_grabs/export_protocol_v3/{family + i}.json", export / f"{family + i}.json")
        families.append({"family": family, "dead_start": 2.4666667 if family == 70980 else 1.9666667, "source": "ogre"})
    return families


def main(install):
    work = ROOT / "extracted/sekiro/build" / f"grabs-roster-{datetime.now():%Y%m%d-%H%M%S}"
    export = work / "export"
    export.mkdir(parents=True)
    native = json.loads((NATIVE / "skeleton.json").read_text())
    target = {b["name"]: i for i, b in enumerate(native["bones"])}
    occupied = {int(r["id"]) for r in json.loads((NATIVE / "all_tae.json").read_text())}
    occupied |= {f + i for f in OGRE_FAMILIES.values() for i in range(5)}  # reserved for the Chained Ogre
    families, models, next_family = export_ogre_families(export), {}, 70700
    assigned = dict(OGRE_FAMILIES)
    skeleton_binder = OGRE / "player_skeleton/c0000.anibnd.dcx.unpacked"
    names = None
    for key, rows in sorted(throws().items()):
        for t in rows:
            k = (t["chr"], t["def"])
            if k not in assigned:
                while any(f in occupied for f in range(next_family, next_family + 5)):
                    next_family += 10
                assigned[k] = next_family
                next_family += 10
            family = assigned[k]
            t["family"] = family
            models.setdefault(key, []).append({kk: t[kk] for kk in ("source_row", "slot", "def", "family")} |
                                              {"pair": {f: t["fields"][f] for f in ("Dist", "DiffAngMin", "DiffAngMax", "upperYRange",
                                               "lowerYRange", "diffAngMyToDef", "isTurnAtker", "atkSorbDmyId", "defSorbDmyId")}})
            if any(f["family"] == family for f in families):
                continue
            grab, binder = find_clip(t["def"])
            death, death_binder = find_clip(t["def"] + 1)
            if grab is None:
                print(f"WARNING {key}: no source player clip for {t['def']}; throw skipped")
                models[key].pop()
                continue
            if names is None:
                compendium = HKX.from_path(binder / "c0000.compendium")
                with source_types(compendium):
                    sk = container(read_animation(skeleton_binder / "skeleton.HKX", compendium)).skeletons[0]
                names = [ascii_name(b.name) for b in sk.bones]
            export_clip(grab, binder, family, names, target, export)
            dead = export_clip(death or grab, death_binder or binder, family + 1, names, target, export)
            frozen = copy.deepcopy(dead)
            frozen.update(anim_id=family + 2, nr_name=f"a000_{family + 2:06d}")
            (export / f"{family + 2}.json").write_text(json.dumps(frozen))
            families.append({"family": family, "dead_start": round(dead["duration"] - 1 / 30, 7), "source": f"{grab.name}/{(death or grab).name}"})
            print(f"{key}: throw {t['slot']} -> player family {family} ({grab.name})", flush=True)
    (work / "families.json").write_text(json.dumps({"families": families}, indent=2))
    nr_dir = work / "nr_clips"
    print(run(TOOL, "nr-anims", export, "c0000", nr_dir).splitlines()[-1])
    player = work / "player"
    player.mkdir()
    run(TOOL, "nr-append-anims", NATIVE / "c0000_a00_hi.anibnd.dcx", nr_dir, player / "c0000_a00_hi.anibnd.dcx", work / "player_bank.json")
    run(TOOL, "nr-receiver-graph", NATIVE / "c0000.behbnd.dcx.unpacked/7000500_c0000.hkx", player / "receiver.hkx",
        work / "player_graph.json", work / "families.json")
    run(TOOL, "nr-receiver-tae", NATIVE / "c0000.anibnd.dcx.unpacked/a00.tae", export, player / "a00.tae",
        work / "player_tae.json", work / "families.json")
    for filename in ("c0000.anibnd.dcx", "c0000.behbnd.dcx"):
        shutil.copy2(NATIVE / filename, player / filename)
    run(TOOL, "binder-replace", player / "c0000.anibnd.dcx", 5000000, player / "a00.tae")
    run(TOOL, "binder-replace", player / "c0000.behbnd.dcx", 7000500, player / "receiver.hkx")
    grabs = {"comment": "Generated by build_sekiro_grabs_roster.py; consumed by build_sekiro_enemy.py.", "models": models,
             "families": families}
    (ROOT / "data/sekiro_grabs.json").write_text(json.dumps(grabs, indent=2) + "\n")
    print(f"{len(families)} player receiver families for {len(models)} models: {work}")
    if install:
        if "nightreign.exe" in subprocess.check_output(["tasklist", "/FI", "IMAGENAME eq nightreign.exe", "/FO", "CSV"], text=True).lower():
            raise RuntimeError("Close Nightreign before installing player archives")
        backup = ROOT / "backups/sekiro_player_grabs" / work.name
        backup.mkdir(parents=True)
        for filename in ("c0000.anibnd.dcx", "c0000.behbnd.dcx", "c0000_a00_hi.anibnd.dcx"):
            target_file = ROOT / "mod/chr" / filename
            if target_file.exists():
                shutil.copy2(target_file, backup / filename)
            shutil.copy2(player / filename, target_file)
            if hashlib.sha256(target_file.read_bytes()).digest() != hashlib.sha256((player / filename).read_bytes()).digest():
                raise RuntimeError(f"install hash mismatch {filename}")
        print("installed player receiver package; backup", backup)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--install", action="store_true")
    main(p.parse_args().install)
