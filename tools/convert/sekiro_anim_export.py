"""Export actual Sekiro spline animations/skeleton using a checked source reader.

Usage: sekiro_anim_export.py <unpacked anibnd directory> <output root>
Output clips/ feeds the existing lossless Nightreign nr-anims writer.
All source assets/JSON payloads remain in ignored extracted/ directories.
"""
import argparse
import hashlib
import json
from pathlib import Path
import re
from ds1_anim_export import export_animation_data
from ds1_skeleton_export import ascii_name
from sekiro_havok import HKX, source_types, read_animation


def container(hkx):
    return next(v.variant for v in hkx.root.namedVariants if type(v.variant).__name__ == "hkaAnimationContainer")


def main(source, out):
    source, out = Path(source), Path(out)
    out.mkdir(parents=True, exist_ok=True)
    clips = out / "clips"
    clips.mkdir(exist_ok=True)
    comp_path = next(source.glob("*.compendium"))
    compendium = HKX.from_path(comp_path)
    report = {"source": str(source), "compendium_sha256": hashlib.sha256(comp_path.read_bytes()).hexdigest(), "clips": []}
    with source_types(compendium) as audit:
        (out / "source_type_audit.json").write_text(json.dumps(audit, indent=2))
        skeleton_path = next(p for p in source.iterdir() if p.name.lower() == "skeleton.hkx")
        sk = container(read_animation(skeleton_path, compendium)).skeletons[0]
        data = {"name": sk.name, "bones": [
            {"name": ascii_name(b.name), "lock_translation": bool(b.lockTranslation), "parent": int(parent),
             "t": list(map(float, pose.translation)), "r": list(map(float, pose.rotation)), "s": list(map(float, pose.scale))}
            for b, parent, pose in zip(sk.bones, sk.parentIndices, sk.referencePose)]}
        (out / "skeleton.json").write_text(json.dumps(data, indent=2))
        for path in sorted(source.glob("a*.hkx")):
            match = re.fullmatch(r"a(\d{3})_(\d{6})\.hkx", path.name)
            if not match:
                raise ValueError(f"Unexpected source animation name {path.name}")
            animation_id = int(match[1]) * 1000000 + int(match[2])
            row = {"source_entry": path.name, "anim_id": animation_id, "nr_name": path.stem,
                   "sha256": hashlib.sha256(path.read_bytes()).hexdigest()}
            try:
                c = container(read_animation(path, compendium))
                if len(c.animations) != 1 or len(c.bindings) != 1:
                    raise ValueError("Expected exactly one animation and binding")
                payload = export_animation_data(c.animations[0], c.bindings[0])
                if any(index < 0 or index >= len(sk.bones) for index in payload["binding"]["transformTrackToBoneIndices"]):
                    raise ValueError("Animation binding references an absent skeleton bone")
                payload.update(anim_id=animation_id, nr_name=path.stem, source_entry=path.name)
                (clips / f"{animation_id}.json").write_text(json.dumps(payload))
                row.update(status="ok", frames=payload["spline"]["numFrames"], duration=payload["duration"],
                           root_motion=len(payload.get("root_motion", {}).get("samples", [])))
            except Exception as ex:
                row.update(status="failed", reason=f"{type(ex).__name__}: {ex}")
            report["clips"].append(row)
            print(path.name, row["status"], row.get("reason", ""), flush=True)
    (clips / "manifest.json").write_text(json.dumps(report, indent=2))
    ok = sum(row["status"] == "ok" for row in report["clips"])
    print(f"Skeleton {len(sk.bones)} bones; exported {ok}/{len(report['clips'])} original clips")
    return 0 if report["clips"] and ok == len(report["clips"]) else 1


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source")
    parser.add_argument("output")
    args = parser.parse_args()
    raise SystemExit(main(args.source, args.output))
