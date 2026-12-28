"""Remove unsupported tracks without re-encoding surviving spline payloads.

Only transform-only little-endian blocks with no extra offset tables are supported.
Every retained quaternion/vector payload is copied byte-for-byte. Block offsets,
header counts and alignment are rebuilt and the result is decoded for validation.
"""
import soulstruct_fixes  # noqa: F401  (ThreeComp48 decoding)
from constrata import BinaryReader
from soulstruct.havok.spline_compression import TrackHeader, TrackVector3, TrackQuaternion, SplineCompressedAnimationData


def subset(raw, count, block_offsets, float_block_offsets, keep):
    if len(set(keep)) != len(keep) or not keep or any(i < 0 or i >= count for i in keep):
        raise ValueError("Invalid retained transform track indices")
    reader = BinaryReader(raw)
    out, new_blocks, new_floats = bytearray(), [], []
    for index, offset in enumerate(block_offsets):
        if reader.position != offset:
            raise ValueError("Unexpected source spline block boundary")
        headers, header_bytes = [], []
        for _ in range(count):
            start = reader.position
            headers.append(TrackHeader.from_reader(reader))
            if reader.position - start != 4:
                raise ValueError("Unsupported spline track header size")
            header_bytes.append(raw[start:reader.position])
        reader.align(4)
        payloads = []
        for header in headers:
            start = reader.position
            TrackVector3.from_reader(reader, header.translation_track_flags, header.translation_quantization, 0.0)
            reader.align(4)
            TrackQuaternion.from_reader(reader, header.rotation_track_flags, header.rotation_quantization)
            reader.align(4)
            TrackVector3.from_reader(reader, header.scale_track_flags, header.scale_quantization, 1.0)
            reader.align(4)
            payloads.append(raw[start:reader.position])
        # floatBlockOffsets are relative to their block (identical to absolute for single-block clips).
        gap = offset + float_block_offsets[index] - reader.position
        # Some clips start the float block at the next 16-byte boundary: accept only zero alignment padding.
        if gap and not (0 < gap < 16 and not any(raw[reader.position:reader.position + gap])):
            raise ValueError(f"Unexpected source float block boundary at block {index}: position {reader.position}, "
                             f"block {offset}, float offset {float_block_offsets[index]}; refusing to lose data")
        reader.align(16)
        new_blocks.append(len(out))
        out.extend(b"".join(header_bytes[i] for i in keep))
        out.extend(b"\0" * (-len(out) % 4))
        out.extend(b"".join(payloads[i] for i in keep))
        new_floats.append(len(out) - new_blocks[-1])
        out.extend(b"\0" * (-len(out) % 16))
    if reader.position != len(raw):
        raise ValueError("Unexpected trailing spline data")
    # Validate decoded values at sampled frames in every retained block. The
    # byte-exact payload copy additionally preserves all intermediate values.
    before = SplineCompressedAnimationData(list(raw), count, len(block_offsets))
    after = SplineCompressedAnimationData(list(out), len(keep), len(block_offsets))
    for original, rebuilt in zip(before.blocks, after.blocks):
        for source_index, track in zip(keep, rebuilt):
            for frame in (0.0, 0.5, 1.0, 32.0, 128.0, 255.0):
                a = original[source_index].get_trs_transform_at_frame(frame)
                b = track.get_trs_transform_at_frame(frame)
                for left, right in ((a.translation, b.translation), (a.rotation, b.rotation), (a.scale, b.scale)):
                    if any(abs(float(x) - float(y)) > 1e-6 for x, y in zip(left.data, right.data)):
                        raise ValueError("Retained spline transform changed during pruning")
    return bytes(out), new_blocks, new_floats
