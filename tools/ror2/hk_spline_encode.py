"""Encode sampled bone transforms as a Havok hkaSplineCompressedAnimation payload (the clip JSON consumed by
`NrTool nr-anims`, the same layout ds1/sekiro_anim_export write for original FromSoftware clips).

    from hk_spline_encode import encode_clip
    clip = encode_clip(frames, fps=30, anim_id=3000, skeleton="c9100", root_motion=samples)
        frames[f][track] = ((tx, ty, tz), (qx, qy, qz, qw), (sx, sy, sz))   local transforms per frame

Every animated channel is a degree-1 B-spline whose control points are the samples (knots 0,0,1..n,n), so the
decoded curve passes exactly through every frame; constant channels are static. Rotations THREECOMP48, positions and
scales 16-bit range quantized. Blocks hold 256 frames (255 intervals) like native clips. The result is decoded again
with tools/convert/hk_spline.py and compared before it is returned.
"""
import base64
import math
from pathlib import Path
import struct
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "convert"))
from hk_spline import decode_clip  # noqa: E402

MAX_FRAMES = 256
POS_EPS, ROT_EPS, SCL_EPS = 1e-5, 1e-6, 1e-5
FRACTAL48 = 0.000043161


def _align(buf, n):
    buf.extend(b"\0" * (-len(buf) % n))


def _quat48(q):
    """THREECOMP48: drop the largest component (index + sign in the top bits), 15-bit others."""
    shift = max(range(4), key=lambda i: abs(q[i]))
    sign = 1 if q[shift] < 0 else 0
    rest = [q[i] for i in range(4) if i != shift]
    v = [max(0, min(0x7FFF, int(round(c / FRACTAL48)) + 16383)) for c in rest]
    x = v[0] | ((shift & 1) << 15)
    y = v[1] | (((shift >> 1) & 1) << 15)
    z = v[2] | (sign << 15)
    return struct.pack("<3H", x, y, z)


def _knots(count):
    # degree 1, count + 1 control points: clamped uniform knots, frame index units (u8)
    return bytes([0] + list(range(count + 1)) + [count])


def _vector(buf, values, default, eps):
    """values: per-frame 3-vectors of one block. Returns the type mask byte (static 0x01<<axis, spline 0x10<<axis)."""
    mask, spline_axes, static_axes = 0, [], []
    for axis in range(3):
        col = [v[axis] for v in values]
        lo, hi = min(col), max(col)
        if hi - lo > eps:
            spline_axes.append((axis, lo, hi))
            mask |= 0x10 << axis
        elif abs(col[0] - default[axis]) > eps:
            static_axes.append((axis, col[0]))
            mask |= 0x01 << axis
    if spline_axes:
        count = len(values) - 1
        buf.extend(struct.pack("<HB", count, 1))
        buf.extend(_knots(count))
        _align(buf, 4)
        statics = dict(static_axes)
        ranges = {a: (lo, hi) for a, lo, hi in spline_axes}
        for axis in range(3):  # ranges / static values in axis order, as the decoder reads them
            if axis in ranges:
                buf.extend(struct.pack("<2f", *ranges[axis]))
            elif axis in statics:
                buf.extend(struct.pack("<f", statics[axis]))
        for v in values:
            for axis, lo, hi in spline_axes:
                buf.extend(struct.pack("<H", int(round((v[axis] - lo) / (hi - lo) * 65535))))
        _align(buf, 4)
    else:
        for axis, value in static_axes:
            buf.extend(struct.pack("<f", value))
        _align(buf, 4)
    return mask


def _rotation(buf, quats):
    if max(max(abs(a - b) for a, b in zip(q, quats[0])) for q in quats) > ROT_EPS:
        count = len(quats) - 1
        buf.extend(struct.pack("<HB", count, 1))
        buf.extend(_knots(count))
        _align(buf, 2)
        for q in quats:
            buf.extend(_quat48(q))
        _align(buf, 4)
        return 0xF0
    if max(abs(a - b) for a, b in zip(quats[0], (0, 0, 0, 1))) > ROT_EPS:
        _align(buf, 2)
        buf.extend(_quat48(quats[0]))
        _align(buf, 4)
        return 0x0F
    _align(buf, 4)
    return 0


def _normalized(frames):
    """Unit quaternions in one hemisphere along each track (splines interpolate control points component-wise)."""
    out = []
    prev = {}
    for frame in frames:
        row = []
        for track, (t, q, s) in enumerate(frame):
            n = math.sqrt(sum(c * c for c in q)) or 1.0
            q = [c / n for c in q]
            p = prev.get(track)
            if p is not None and sum(a * b for a, b in zip(p, q)) < 0:
                q = [-c for c in q]
            prev[track] = q
            row.append((tuple(t), tuple(q), tuple(s)))
        out.append(row)
    return out


def encode_clip(frames, fps, anim_id, skeleton, root_motion=None, nr_name=None, track_bones=None):
    frames = _normalized(frames)
    tracks = len(frames[0])
    n = len(frames)
    if n < 2:
        frames = frames * 2
        n = 2
    blocks = max(1, math.ceil((n - 1) / (MAX_FRAMES - 1)))
    data, block_offsets, float_offsets = bytearray(), [], []
    for b in range(blocks):
        first = b * (MAX_FRAMES - 1)
        rows = frames[first:min(n, first + MAX_FRAMES)]
        start = len(data)
        block_offsets.append(start)
        header_at = len(data)
        data.extend(b"\0" * (4 * tracks))
        _align(data, 4)
        masks = []
        for k in range(tracks):
            pos = _vector(data, [r[k][0] for r in rows], (0.0, 0.0, 0.0), POS_EPS)
            rot = _rotation(data, [r[k][1] for r in rows])
            scl = _vector(data, [r[k][2] for r in rows], (1.0, 1.0, 1.0), SCL_EPS)
            masks.append((pos, rot, scl))
        for k, (pos, rot, scl) in enumerate(masks):
            quant = 1 | (2 << 2) | (1 << 6)  # pos 16-bit, rot THREECOMP48, scale 16-bit
            data[header_at + 4 * k:header_at + 4 * k + 4] = bytes([quant, pos, rot, scl])
        float_offsets.append(len(data) - start)
        _align(data, 16)
    duration = (n - 1) / fps
    block_duration = (MAX_FRAMES - 1) / fps
    clip = {"class": "hkaSplineCompressedAnimation", "duration": duration, "numberOfTransformTracks": tracks,
            "numberOfFloatTracks": 0,
            "spline": {"numFrames": n, "numBlocks": blocks, "maxFramesPerBlock": MAX_FRAMES, "maskAndQuantizationSize": 4 * tracks,
                       "blockDuration": block_duration, "blockInverseDuration": 1 / block_duration, "frameDuration": 1 / fps, "endian": 0},
            "spline_lists": {"blockOffsets": block_offsets, "floatBlockOffsets": float_offsets, "transformOffsets": [], "floatOffsets": []},
            "data_b64": base64.b64encode(bytes(data)).decode(), "annotations": [],
            "binding": {"originalSkeletonName": skeleton, "transformTrackToBoneIndices": list(track_bones or range(tracks)),
                        "floatTrackToFloatSlotIndices": [], "blendHint": 0},
            "anim_id": anim_id, "nr_name": nr_name or f"a{anim_id // 1000000:03d}_{anim_id % 1000000:06d}"}
    if root_motion is not None:
        clip["root_motion"] = {"up": [0.0, 1.0, 0.0, 0.0], "forward": [0.0, 0.0, 1.0, 0.0], "duration": duration,
                               "samples": [list(map(float, s)) for s in root_motion]}
    verify(clip, frames)
    return clip


def verify(clip, frames, tol_pos=None, tol_rot=2e-4):
    """Decode every frame back and compare with the source samples (quantization tolerance per channel range)."""
    n = len(frames)
    # 16-bit range quantization: error <= range/65535 per axis; tolerance from each track's own extent
    extent = [max(max(abs(c) for c in frames[f][k][0]) for f in range(n)) for k in range(len(frames[0]))]
    for f in range(n):
        decoded = decode_clip(clip, f)
        for k, (t, q, s) in enumerate(frames[f]):
            dt, dq, ds = decoded[k]
            if max(abs(a - b) for a, b in zip(t, dt)) > (tol_pos or max(1e-4, 4e-5 * extent[k])):
                raise ValueError(f"frame {f} track {k}: translation {t} decoded {dt}")
            if min(sum(abs(a - b) for a, b in zip(q, dq)), sum(abs(a + b) for a, b in zip(q, dq))) > tol_rot * 4 * 10:
                raise ValueError(f"frame {f} track {k}: rotation {q} decoded {dq}")
            if max(abs(a - b) for a, b in zip(s, ds)) > 1e-3 * max(1.0, max(abs(c) for c in s)):
                raise ValueError(f"frame {f} track {k}: scale {s} decoded {ds}")
