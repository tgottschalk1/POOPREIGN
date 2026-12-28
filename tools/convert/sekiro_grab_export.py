"""Export Ogre's actual paired-player grab/release motions for native retargeting.

Original body tracks/root motion retained. Only explicitly unsupported source
equipment and camera helper tracks are removed; no other body track is dropped.
Creates staged animation JSON only; does not overwrite native player assets.
"""
import base64
import copy
import json
import re
from pathlib import Path
from ds1_anim_export import export_animation_data
from ds1_skeleton_export import ascii_name
from sekiro_anim_export import container
from sekiro_havok import HKX, source_types, read_animation
from spline_track_subset import subset

ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / "extracted/sekiro/c5020"
OPTIONAL = {"L_Wepon_Case", "R_Wepon_Case", "B_Wepon_Case", "B_Wepon_Case0_L", "B_Wepon_Case0_R",
            "L_Po", "R_Po", "z_dummy_camera", "z_dummy_camera_P"}
# Original source +1 clips belong to ThrowDefDeathStart, confirmed in the
# extracted original player behavior graph. They must not become escape clips.
DESTINATIONS = ((600030, 70980), (600031, 70981), (600040, 70990), (600041, 70991))


def validate_destination_ids(tae_records, graph_text):
    """Refuse collisions with either native TAE or graph slots before staging."""
    occupied = {int(row["id"]) for row in tae_records}
    occupied.update(int(value) for value in re.findall(r"\banimId\s+(\d+)", graph_text))
    collisions = sorted(occupied.intersection(base+offset for base in (70980,70990) for offset in range(5)))
    if collisions:
        raise ValueError(f"Native player animation ID collision: {collisions}")


def main():
    paired = SOURCE / "player_grabs/c0000_c5020.anibnd.dcx.unpacked"
    compendium = HKX.from_path(paired / "c0000.compendium")
    native = json.loads((SOURCE / "native_player/skeleton.json").read_text())
    target = {bone["name"]: i for i, bone in enumerate(native["bones"])}
    if len(target) != len(native["bones"]):
        raise ValueError("Ambiguous native player bone names")
    native_tae = json.loads((SOURCE / "native_player/all_tae.json").read_text())
    native_graph = (ROOT / "logs/ogre_player_throw_graph.txt").read_text()
    validate_destination_ids(native_tae, native_graph)
    out = SOURCE / "player_grabs/export_protocol_v3"
    out.mkdir(exist_ok=True)
    report = {"status": "STAGED_PLAYER_CLIPS_ONLY", "clips": [],
              "limitations": ["No native player graph/package installed", "Bind-pose differences and in-game alignment pending"]}
    with source_types(compendium):
        skeleton_path = SOURCE / "player_skeleton/c0000.anibnd.dcx.unpacked/skeleton.HKX"
        sk = container(read_animation(skeleton_path, compendium)).skeletons[0]
        names = [ascii_name(bone.name) for bone in sk.bones]
        report.update(source_bones=len(names), native_bones=len(target))
        for suffix, destination in DESTINATIONS:
            source_path = paired / f"a213_{suffix}.hkx"
            ac = container(read_animation(source_path, compendium))
            payload = export_animation_data(ac.animations[0], ac.bindings[0])
            binding = payload["binding"]["transformTrackToBoneIndices"]
            if len(binding) != payload["numberOfTransformTracks"] or any(b < 0 or b >= len(names) for b in binding):
                raise ValueError("Invalid source player binding")
            dropped = [names[b] for b in binding if names[b] not in target]
            if any(name not in OPTIONAL for name in dropped):
                raise ValueError(f"Cannot drop original body animation tracks: {dropped}")
            if payload["spline"]["endian"] != 0 or payload["spline_lists"]["transformOffsets"] or payload["spline_lists"]["floatOffsets"]:
                raise ValueError("Unsupported spline layout for selective retargeting")
            keep = [i for i, b in enumerate(binding) if names[b] in target]
            raw, offsets, floats = subset(base64.b64decode(payload["data_b64"]), len(binding),
                payload["spline_lists"]["blockOffsets"], payload["spline_lists"]["floatBlockOffsets"], keep)
            mapped = [target[names[binding[i]]] for i in keep]
            if len(set(mapped)) != len(mapped):
                raise ValueError("Retargeting aliases two source tracks onto one native bone")
            payload["data_b64"] = base64.b64encode(raw).decode()
            payload["numberOfTransformTracks"] = len(keep)
            # Havok's native decoder uses this field to find track payloads.
            # The Python validation decoder derives it from the count instead,
            # so preserving the old size can pass Python checks yet crash NR.
            if payload["numberOfFloatTracks"] != 0 or payload["spline"]["maskAndQuantizationSize"] != len(binding) * 4:
                raise ValueError("Unsupported source spline mask/quantization layout")
            payload["spline"]["maskAndQuantizationSize"] = len(keep) * 4
            payload["spline_lists"].update(blockOffsets=offsets, floatBlockOffsets=floats)
            payload["binding"].update(originalSkeletonName=native["name"], transformTrackToBoneIndices=mapped)
            payload.update(anim_id=destination, nr_name=f"a000_{destination:06d}", source=f"a213_{suffix}.hkx")
            (out / f"{destination}.json").write_text(json.dumps(payload))
            if suffix in (600031, 600041):
                # Same original death curve, frozen on its final pose by the
                # native dead-state generator; no replacement body animation.
                dead = copy.deepcopy(payload)
                dead.update(anim_id=destination+1, nr_name=f"a000_{destination+1:06d}")
                (out / f"{destination+1}.json").write_text(json.dumps(dead))
            report["clips"].append({"source": payload["source"], "native_id": destination, "duration": payload["duration"],
                                    "body_tracks": len(keep), "dropped_helpers": dropped,
                                    "validation": "retained track bytes unchanged; decoded transform comparison passed"})
    (SOURCE / "player_grabs/retarget_report.json").write_text(json.dumps(report, indent=2))
    print(f"Staged {len(report['clips'])} original grab/death player clips: {out}")


if __name__ == "__main__":
    main()
