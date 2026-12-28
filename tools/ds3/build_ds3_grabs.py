"""Stage DS3 paired grabs on the installed player package, preserving existing receivers.

Original DS3 victim motion is rebound by bone name to the native player skeleton.
Owner states and ThrowParam rows are consumed by build_ds3_enemy.py. No source
assets are stored outside extracted/. Install only with Nightreign closed.
"""
import argparse
import base64
import copy
from datetime import datetime
import hashlib
from pathlib import Path
import shutil
import sys

sys.path.insert(0, str(Path(__file__).parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "bloodborne"))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "convert"))
import bb_anim_export
from ds1_anim_export import export_animation_data
from ds1_skeleton_export import ascii_name
from spline_track_subset import subset
from sekiro_grab_export import OPTIONAL
import ds3_params
from ds3_common import ROOT, OUT, fetch, roster, read_json, write_json, nrtool, game_running
from soulstruct.containers import Binder

NATIVE = ROOT / "extracted/sekiro/c5020/native_player"


def stage():
    if game_running():
        raise RuntimeError("Close Nightreign before building player receivers")
    work = OUT / "build" / f"player-grabs-{datetime.now():%Y%m%d-%H%M%S}"
    export, player = work / "export", work / "player"
    export.mkdir(parents=True)
    player.mkdir()
    source = Binder.from_path(fetch("/chr/c0000.anibnd.dcx"))
    skeleton_entry = next(e for e in source.entries if "skeleton" in e.name.lower())
    sk = bb_anim_export.read_skeleton(skeleton_entry.data).skeleton.skeleton
    names = [ascii_name(b.name) for b in sk.bones]
    native = read_json(NATIVE / "skeleton.json")
    target = {b["name"]: i for i, b in enumerate(native["bones"])}
    clips = Binder.from_path(fetch("/chr/c0000_a00_hi.anibnd.dcx"))
    entries = {bb_anim_export.entry_name(e).lower(): e for e in clips.entries}
    current = ROOT / "mod/chr"
    nrtool("binder-get", current / "c0000.anibnd.dcx", 5000000, work / "input.tae")
    nrtool("tae-dump", work / "input.tae", "NR", "--json", work / "input_tae.json", cwd=ROOT / "tools/smithbox")
    occupied = {a["id"] for a in read_json(work / "input_tae.json")}
    configured = read_json(ROOT / "data/ds3_grabs.json") if (ROOT / "data/ds3_grabs.json").exists() else {"models": {}}
    existing = {g["source_row"]: g for gs in configured["models"].values() for g in gs}
    families, models = [], {}
    next_family = 76000

    def export_clip(anim, destination):
        entry = entries.get(f"a000_{anim:06d}.hkx")
        if entry is None:
            raise ValueError(f"DS3 player grab clip {anim} missing")
        hkx, _ = bb_anim_export.read_animation(entry.data, ("pc",))
        ac = hkx.animation_container
        payload = export_animation_data(ac.hkx_animation, ac.hkx_binding)
        binding = payload["binding"]["transformTrackToBoneIndices"]
        dropped = [names[b] for b in binding if b >= 0 and names[b] not in target]
        if any(n not in OPTIONAL for n in dropped):
            raise ValueError(f"DS3 player bones not mapped: {dropped}")
        keep = [i for i, b in enumerate(binding) if b >= 0 and names[b] in target]
        raw, offsets, floats = subset(base64.b64decode(payload["data_b64"]), len(binding),
                                      payload["spline_lists"]["blockOffsets"], payload["spline_lists"]["floatBlockOffsets"], keep)
        payload["data_b64"] = base64.b64encode(raw).decode()
        payload["numberOfTransformTracks"] = len(keep)
        payload["spline"]["maskAndQuantizationSize"] = 4 * len(keep)
        payload["spline_lists"].update(blockOffsets=offsets, floatBlockOffsets=floats)
        payload["binding"].update(originalSkeletonName="c0000", transformTrackToBoneIndices=[target[names[binding[i]]] for i in keep])
        payload.update(anim_id=destination, nr_name=f"a000_{destination:06d}", source=entry.name)
        write_json(export / f"{destination}.json", payload, indent=None)
        return payload

    throws = ds3_params.table("ThrowParam")
    for model in roster()["models"]:
        rows = [(i, f) for i, f in throws.items() if f["AtkChrId"] == int(model["chr"][1:]) and f["DefChrId"] == 0 and f["defAnimId"] > 0]
        if len(rows) > 10:
            raise ValueError(f"{model['key']}: more than ten native owner families")
        for index, (row_id, f) in enumerate(sorted(rows)):
            if row_id in existing:
                models.setdefault(model["key"], []).append(existing[row_id])
                continue
            while any(next_family + k in occupied for k in range(5)):
                next_family += 10
            family = next_family
            next_family += 10
            occupied.update(range(family, family + 5))
            payload = export_clip(f["defAnimId"], family)
            death_id = f["defAnimId"] + 1
            dead = export_clip(death_id if f"a000_{death_id:06d}.hkx" in entries else f["defAnimId"], family + 1)
            frozen = copy.deepcopy(dead)
            frozen.update(anim_id=family + 2, nr_name=f"a000_{family + 2:06d}")
            write_json(export / f"{family + 2}.json", frozen, indent=None)
            families.append({"family": family, "dead_start": max(0, dead["duration"] - 1 / 30)})
            pair = {k: f[k] for k in ("Dist", "DiffAngMin", "DiffAngMax", "upperYRange", "lowerYRange", "diffAngMyToDef", "isTurnAtker", "atkSorbDmyId", "defSorbDmyId")}
            models.setdefault(model["key"], []).append({"source_row": row_id, "source_type": f["throwTypeId"], "owner": f["atkAnimId"],
                                                       "slot": 4100 + index * 10, "owner_state": f["atkAnimId"], "def": f["defAnimId"], "family": family, "pair": pair})
    write_json(work / "families.json", {"families": families})
    if families:
        nrtool("nr-anims", export, "c0000", work / "clips")
        nrtool("nr-append-anims", current / "c0000_a00_hi.anibnd.dcx", work / "clips", player / "c0000_a00_hi.anibnd.dcx", work / "bank.json")
        nrtool("binder-get", current / "c0000.behbnd.dcx", 7000500, work / "input.hkx")
        nrtool("nr-receiver-graph", work / "input.hkx", work / "receiver.hkx", work / "graph.json", work / "families.json")
        nrtool("nr-receiver-tae", work / "input.tae", export, work / "a00.tae", work / "tae.json", work / "families.json")
        for filename in ("c0000.anibnd.dcx", "c0000.behbnd.dcx"):
            shutil.copy2(current / filename, player / filename)
        nrtool("binder-replace", player / "c0000.anibnd.dcx", 5000000, work / "a00.tae")
        nrtool("binder-replace", player / "c0000.behbnd.dcx", 7000500, work / "receiver.hkx")
    config = {"comment": "Original DS3 victim clips; native paired state protocol. Generated by build_ds3_grabs.py.", "models": models, "work": str(work)}
    write_json(work / "grabs.json", config)
    print(f"{len(families)} new receiver families for {len(models)} models staged at {work}")
    return work


def install(work):
    if game_running():
        raise RuntimeError("Close Nightreign before installing player receivers")
    backup = ROOT / "backups/ds3_grabs" / work.name
    backup.mkdir(parents=True, exist_ok=True)
    for p in (work / "player").glob("*.dcx"):
        target = ROOT / "mod/chr" / p.name
        shutil.copy2(target, backup / p.name)
        shutil.copy2(p, target)
        if hashlib.sha256(p.read_bytes()).digest() != hashlib.sha256(target.read_bytes()).digest():
            raise RuntimeError(f"grab package hash mismatch: {p.name}")
    shutil.copy2(work / "grabs.json", ROOT / "data/ds3_grabs.json")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--install", action="store_true")
    args = parser.parse_args()
    result = stage()
    if args.install:
        install(result)
