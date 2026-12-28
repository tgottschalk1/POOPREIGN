"""Export every Havok animation of a DARK SOULS REMASTERED character (hk2015 tagfiles in cXXXX.anibnd.dcx) as JSON
for `NrTool nr-anims`, which re-wraps them as Nightreign hk2018 tagfiles.

    python ds1_anim_export.py <dsr cXXXX.anibnd.dcx> <out dir>

Nothing is decompressed or re-encoded: Havok's spline-compressed block format is the same in 2015 and 2018, so the
raw spline header + data, binding (track -> bone index) and extracted motion (root motion samples) are carried over
as they are. Output: <out dir>/<anim id>.json per clip + manifest.json (ok / failed with reason - nothing is dropped
silently).
"""
import base64
import json
import re
import sys
from pathlib import Path

from soulstruct.containers import Binder
from soulstruct.havok.fromsoft.darksouls1r import AnimationHKX

SPLINE_FIELDS = ("numFrames", "numBlocks", "maxFramesPerBlock", "maskAndQuantizationSize", "blockDuration",
                 "blockInverseDuration", "frameDuration", "endian")
SPLINE_LISTS = ("blockOffsets", "floatBlockOffsets", "transformOffsets", "floatOffsets")


def vec(v):
    return [float(x) for x in v]


def export_clip(data: bytes) -> dict:
    hkx = AnimationHKX.from_bytes(data)
    c = hkx.animation_container
    return export_animation_data(c.hkx_animation, c.hkx_binding)


def export_animation_data(a, b) -> dict:
    """Common lossless spline payload for source readers and NrTool nr-anims."""
    kind = type(a).__name__
    if kind != "hkaSplineCompressedAnimation":
        raise ValueError(f"unsupported animation class {kind} (only spline-compressed is re-wrapped)")
    out = {
        "class": kind,
        "duration": float(a.duration),
        "numberOfTransformTracks": int(a.numberOfTransformTracks),
        "numberOfFloatTracks": int(a.numberOfFloatTracks),
        "spline": {k: (float(getattr(a, k)) if isinstance(getattr(a, k), float) else int(getattr(a, k))) for k in SPLINE_FIELDS},
        "spline_lists": {k: [int(x) for x in getattr(a, k)] for k in SPLINE_LISTS},
        "data_b64": base64.b64encode(bytes(int(x) for x in a.data)).decode(),
    }
    em = a.extractedMotion
    if em is not None:
        if type(em).__name__ != "hkaDefaultAnimatedReferenceFrame":
            raise ValueError(f"unsupported extracted motion {type(em).__name__}")
        out["root_motion"] = {"up": vec(em.up), "forward": vec(em.forward), "duration": float(em.duration),
                              "samples": [vec(s) for s in em.referenceFrameSamples]}
    # DS1 stores one annotation track per bone, normally empty; keep only real annotations
    ann = [{"track": t.trackName, "annotations": [{"time": float(x.time), "text": x.text} for x in t.annotations]}
           for t in a.annotationTracks if len(t.annotations) > 0]
    out["annotations"] = ann
    out["annotation_tracks_dropped_empty"] = sum(1 for t in a.annotationTracks if len(t.annotations) == 0)
    out["binding"] = {"originalSkeletonName": b.originalSkeletonName,
                      "transformTrackToBoneIndices": [int(x) for x in b.transformTrackToBoneIndices],
                      "floatTrackToFloatSlotIndices": [int(x) for x in b.floatTrackToFloatSlotIndices],
                      "blendHint": int(b.blendHint)}
    if out["binding"]["floatTrackToFloatSlotIndices"] or out["numberOfFloatTracks"]:
        raise ValueError("float tracks present (not handled yet)")
    return out


def main(anibnd_path, out_dir):
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    b = Binder.from_path(anibnd_path)
    manifest = {"source": str(anibnd_path), "clips": []}
    for e in b.entries:
        name = e.name.split("\\")[-1]
        m = re.fullmatch(r"a(\d\d)_(\d{4})\.hkx", name.lower())
        if not m:
            continue
        group, num = int(m.group(1)), int(m.group(2))
        anim_id = group * 1000000 + num  # TAE id: DS1 aXX_YYYY -> NR a0XX_00YYYY
        row = {"source_entry": name, "source_entry_id": e.entry_id, "anim_id": anim_id,
               "nr_name": f"a{group:03d}_{num:06d}"}
        try:
            clip = export_clip(e.data)
            clip.update(anim_id=anim_id, nr_name=row["nr_name"], source_entry=name)
            (out_dir / f"{anim_id}.json").write_text(json.dumps(clip))
            row.update(status="ok", frames=clip["spline"]["numFrames"], duration=clip["duration"],
                       root_motion=len(clip.get("root_motion", {}).get("samples", [])))
        except Exception as ex:  # noqa: BLE001 - every failure is reported in the manifest
            row.update(status="failed", reason=f"{type(ex).__name__}: {ex}"[:300])
        manifest["clips"].append(row)
        print(f"{row['anim_id']:>8} {row['nr_name']} {row['status']} {row.get('reason', '')}")
    (out_dir / "manifest.json").write_text(json.dumps(manifest, indent=1))
    ok = sum(1 for r in manifest["clips"] if r["status"] == "ok")
    print(f"exported {ok}/{len(manifest['clips'])} clips -> {out_dir}")
    return 0 if ok == len(manifest["clips"]) else 1


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:3]))
