"""Bloodborne cXXXX.anibnd.dcx (hk_2014 packfiles) -> skeleton.json + clips/<anim id>.json for NrTool nr-skeleton /
nr-anims, the same lossless spline payload the DS1 and Sekiro imports use (nothing is decompressed or re-encoded).

    tools/.venv/Scripts/python.exe tools/bloodborne/bb_anim_export.py <anibnd.dcx> <out dir> [--layouts ps4,pc]

Each clip is read with the hk2014 class layout that decodes it consistently (bb_havok.py: PS4 first, PC for the DS3
fixture); the layout is recorded per clip. Every clip is listed in clips/manifest.json as ok or failed with its reason.
Animation ids: aGGG_NNNNNN.hkx -> GGG * 1000000 + NNNNNN (the TAE id), kept as the Nightreign clip name.
"""
import argparse
import base64
import hashlib
import json
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "convert"))
from bb_havok import read_animation, read_skeleton  # noqa: E402
from ds1_anim_export import export_animation_data  # noqa: E402
from ds1_skeleton_export import ascii_name  # noqa: E402
from spline_track_subset import subset  # noqa: E402
from soulstruct.containers import Binder  # noqa: E402


def prune_unbound(payload):
    """Remove transform tracks bound to no bone (binding -1, e.g. DS3 c5110's extra 'Pus of Man' tracks in clips of the
    plain rig): the retained spline bytes are copied unchanged and decoded for validation (spline_track_subset.py, as
    for the Sekiro grab receivers). Returns the number of removed tracks."""
    binding = payload["binding"]["transformTrackToBoneIndices"]
    if payload["numberOfFloatTracks"] != 0 or payload["spline"]["maskAndQuantizationSize"] != len(binding) * 4:
        raise ValueError("unbound tracks in an unsupported spline mask/quantization layout")
    keep = [i for i, b in enumerate(binding) if b >= 0]
    raw, offsets, floats = subset(base64.b64decode(payload["data_b64"]), len(binding), payload["spline_lists"]["blockOffsets"],
                                  payload["spline_lists"]["floatBlockOffsets"], keep)
    payload["data_b64"] = base64.b64encode(raw).decode()
    payload["numberOfTransformTracks"] = len(keep)
    payload["spline"]["maskAndQuantizationSize"] = len(keep) * 4
    payload["spline_lists"].update(blockOffsets=offsets, floatBlockOffsets=floats)
    payload["binding"]["transformTrackToBoneIndices"] = [binding[i] for i in keep]
    return len(binding) - len(keep)


def entry_name(entry):
    return entry.name.replace("\\", "/").split("/")[-1]


def export(anibnd, out, layouts=("ps4", "pc")):
    out = Path(out)
    clips_dir = out / "clips"
    clips_dir.mkdir(parents=True, exist_ok=True)
    binder = Binder.from_path(anibnd)
    skeleton_entry = next((e for e in binder.entries if entry_name(e).lower() == "skeleton.hkx"), None)
    if skeleton_entry is None:
        raise ValueError(f"{anibnd}: no skeleton.hkx")
    sk = read_skeleton(skeleton_entry.data).skeleton.skeleton
    skeleton = {"name": sk.name, "bones": [
        {"name": ascii_name(b.name), "lock_translation": bool(b.lockTranslation), "parent": int(parent),
         "t": list(map(float, pose.translation)), "r": list(map(float, pose.rotation)), "s": list(map(float, pose.scale))}
        for b, parent, pose in zip(sk.bones, sk.parentIndices, sk.referencePose)]}
    (out / "skeleton.json").write_text(json.dumps(skeleton, indent=1))
    report = {"source": str(anibnd), "skeleton_bones": len(skeleton["bones"]), "clips": []}
    for e in binder.entries:
        name = entry_name(e)
        m = re.fullmatch(r"a(\d{3})_(\d{6})\.hkx", name, re.I)
        if not m:
            continue
        anim_id = int(m[1]) * 1000000 + int(m[2])
        row = {"source_entry": name, "source_entry_id": e.entry_id, "anim_id": anim_id, "nr_name": name[:-4].lower(),
               "sha256": hashlib.sha256(e.data).hexdigest()}
        try:
            hkx, layout = read_animation(e.data, layouts)
            c = hkx.animation_container
            payload = export_animation_data(c.hkx_animation, c.hkx_binding)
            if -1 in payload["binding"]["transformTrackToBoneIndices"]:
                row["pruned_unbound_tracks"] = prune_unbound(payload)
            bad = [i for i in payload["binding"]["transformTrackToBoneIndices"] if not 0 <= i < len(sk.bones)]
            if bad:
                raise ValueError(f"binding references absent skeleton bones {bad[:5]}")
            payload.update(anim_id=anim_id, nr_name=row["nr_name"], source_entry=name, hk2014_layout=layout)
            (clips_dir / f"{anim_id}.json").write_text(json.dumps(payload))
            row.update(status="ok", layout=layout, frames=payload["spline"]["numFrames"], duration=payload["duration"],
                       root_motion=len(payload.get("root_motion", {}).get("samples", [])),
                       annotations=sum(len(t["annotations"]) for t in payload["annotations"]))
        except Exception as ex:  # noqa: BLE001 - every failure is reported, nothing is dropped silently
            row.update(status="failed", reason=f"{type(ex).__name__}: {ex}"[:400])
        report["clips"].append(row)
    report["clips"].sort(key=lambda r: r["anim_id"])
    (clips_dir / "manifest.json").write_text(json.dumps(report, indent=1))
    ok = sum(r["status"] == "ok" for r in report["clips"])
    layouts_used = sorted({r.get("layout") for r in report["clips"] if r.get("layout")})
    print(f"skeleton {len(skeleton['bones'])} bones; exported {ok}/{len(report['clips'])} clips (hk2014 layout {layouts_used}) -> {out}")
    return report


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("anibnd")
    p.add_argument("out")
    p.add_argument("--layouts", default="ps4,pc")
    a = p.parse_args()
    report = export(a.anibnd, a.out, tuple(a.layouts.split(",")))
    return 0 if report["clips"] and all(r["status"] == "ok" for r in report["clips"]) else 1


if __name__ == "__main__":
    sys.exit(main())
