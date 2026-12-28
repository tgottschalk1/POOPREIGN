"""Give a spline-compressed clip a constant reference-pose track for every skeleton bone it does not animate.

Source games hold an untracked bone at its reference pose (DARK SOULS III also drives some, e.g. Gundyr's 'XXX_'
armour plates, by physics afterwards). Nightreign does not: an untracked skinned bone collapses and its vertices
stretch across the screen (DS3 Gundyr, 2026-10-26). Each added track is the bone's local reference transform packed
as a static track (soulstruct's own TrackVector3 / TrackQuaternion packers, ThreeComp40 rotation) and appended after
the clip's tracks in every block. Every retained track is copied byte for byte; the result is decoded and checked:
original tracks unchanged, added tracks equal to the reference pose within quantisation.
Only transform-only clips (no float tracks) with the plain 4-byte-per-track mask layout are supported.
"""
import base64
import struct

import soulstruct_fixes  # noqa: F401  (ThreeComp48 decoding)
from constrata import BinaryReader
from soulstruct.havok.spline_compression import (Quaternion, RotationQuantizationType, ScalarQuantizationType, TrackHeader,
                                                TrackQuaternion, TrackVector3, SplineCompressedAnimationData)


def _static_track(t, r, s):
    translation = TrackVector3(float(t[0]), float(t[1]), float(t[2]), None, ScalarQuantizationType.Bits16)
    rotation = TrackQuaternion(Quaternion([float(x) for x in r]), None, RotationQuantizationType.ThreeComp40, b"")
    scale = TrackVector3(float(s[0]), float(s[1]), float(s[2]), None, ScalarQuantizationType.Bits16)
    header = TrackHeader(ScalarQuantizationType.Bits16, RotationQuantizationType.ThreeComp40, ScalarQuantizationType.Bits16,
                         translation.get_flags(0.0), rotation.get_flags(), scale.get_flags(1.0))
    body = bytearray()
    for part in (translation.pack(0.0), rotation.pack(), scale.pack(1.0)):
        body += part
        body += b"\0" * (-len(body) % 4)
    return header.pack(), bytes(body)


def _blocks(raw, count, block_offsets, float_block_offsets):
    """[(header bytes per track, payload bytes per track)] per block, reading exactly like spline_track_subset."""
    reader = BinaryReader(raw)
    out = []
    for index, offset in enumerate(block_offsets):
        if reader.position != offset:
            raise ValueError("Unexpected source spline block boundary")
        headers, header_bytes = [], []
        for _ in range(count):
            start = reader.position
            headers.append(TrackHeader.from_reader(reader))
            header_bytes.append(raw[start:reader.position])
        reader.align(4)
        payloads = []
        for h in headers:
            start = reader.position
            TrackVector3.from_reader(reader, h.translation_track_flags, h.translation_quantization, 0.0)
            reader.align(4)
            TrackQuaternion.from_reader(reader, h.rotation_track_flags, h.rotation_quantization)
            reader.align(4)
            TrackVector3.from_reader(reader, h.scale_track_flags, h.scale_quantization, 1.0)
            reader.align(4)
            payloads.append(raw[start:reader.position])
        gap = offset + float_block_offsets[index] - reader.position
        if gap and not (0 < gap < 16 and not any(raw[reader.position:reader.position + gap])):
            raise ValueError(f"Unexpected float block boundary at block {index}; refusing to lose data")
        reader.align(16)
        out.append((header_bytes, payloads))
    if reader.position != len(raw):
        raise ValueError("Unexpected trailing spline data")
    return out


def fill_reference(payload, bones):
    """payload: exported clip (ds1_anim_export.export_animation_data shape); bones: skeleton.json bones (t, r, s).
    Adds a static reference-pose track for every bone the binding lacks. Returns the number of added tracks."""
    binding = payload["binding"]["transformTrackToBoneIndices"]
    missing = [i for i in range(len(bones)) if i not in set(binding)]
    if not missing:
        return 0
    count = len(binding)
    if payload["numberOfFloatTracks"] != 0 or payload["spline"]["maskAndQuantizationSize"] != count * 4:
        raise ValueError("reference-pose fill needs a transform-only clip with 4-byte track masks")
    raw = base64.b64decode(payload["data_b64"])
    lists = payload["spline_lists"]
    added = [_static_track(bones[i]["t"], bones[i]["r"], bones[i]["s"]) for i in missing]
    out, new_blocks, new_floats = bytearray(), [], []
    for header_bytes, payloads in _blocks(raw, count, lists["blockOffsets"], lists["floatBlockOffsets"]):
        new_blocks.append(len(out))
        out += b"".join(header_bytes) + b"".join(h for h, _ in added)
        out += b"\0" * (-len(out) % 4)
        out += b"".join(payloads) + b"".join(p for _, p in added)
        new_floats.append(len(out) - new_blocks[-1])
        out += b"\0" * (-len(out) % 16)
    total = count + len(missing)
    before = SplineCompressedAnimationData(list(raw), count, len(lists["blockOffsets"]))
    after = SplineCompressedAnimationData(list(out), total, len(new_blocks))
    for original, rebuilt in zip(before.blocks, after.blocks):
        for i in range(count):
            for frame in (0.0, 1.0, 37.0, 255.0):
                a, b = original[i].get_trs_transform_at_frame(frame), rebuilt[i].get_trs_transform_at_frame(frame)
                for left, right in ((a.translation, b.translation), (a.rotation, b.rotation), (a.scale, b.scale)):
                    if any(abs(float(x) - float(y)) > 1e-6 for x, y in zip(left.data, right.data)):
                        raise ValueError("Existing spline track changed while adding reference-pose tracks")
        for k, bone in enumerate(missing):
            m = rebuilt[count + k].get_trs_transform_at_frame(0.0)
            bt = bones[bone]
            if (any(abs(float(x) - float(y)) > 1e-4 for x, y in zip(m.translation.data, bt["t"])) or
                    any(abs(float(x) - float(y)) > 1e-4 for x, y in zip(m.scale.data, bt["s"])) or
                    abs(abs(sum(float(x) * float(y) for x, y in zip(m.rotation.data, bt["r"]))) - 1.0) > 1e-3):
                raise ValueError(f"Added reference track for bone {bone} does not decode to its reference pose")
    payload["data_b64"] = base64.b64encode(bytes(out)).decode()
    payload["numberOfTransformTracks"] = total
    payload["spline"]["maskAndQuantizationSize"] = total * 4
    lists.update(blockOffsets=new_blocks, floatBlockOffsets=new_floats)
    payload["binding"]["transformTrackToBoneIndices"] = binding + missing
    return len(missing)
