"""MONSTER HUNTER: WORLD .lmt (motion list) reader. Own implementation; the layout was learned from
MHW-Free-HyperKinetics (AsteriskAmpersand, read as documentation only, not imported or run).

Layout (little endian):
  header   "LMT\\0", u16 version, u16 entry count, 8 bytes, then u64 offsets[count] (0 = empty slot)
  motion   u64 track offset, u32 track count, u32 frame count, i32 loop frame, 12 pad, f32[4] end translation,
           f32[4] end rotation (x y z w), u8 flags, 2 pad, u8 flags2, 20 pad, u64 timeline (TIML) offset = 96 bytes
  track    u8 buffer type, u8 usage (0/3 rotation, 1/4 translation, 2/5 scale), u8 joint type, u8, i32 bone id
           (bone function id, -1 = root), f32 weight, i32 buffer size, i64 buffer offset, f32[4] basis,
           i64 lerp offset (-> f32[4] mult, f32[4] add) = 48 bytes
Key timing: the basis is the value at frame 0; buffered keys start at frame 1 and each key's `frame` field is the
number of frames to the next key. Root rotation / translation tracks end at frame count + 1 with the motion's end
rotation / translation (the travel of the whole move).
"""
from dataclasses import dataclass, field
import bisect
import struct

import numpy as np

# buffer type -> (bytes per key, element format, [(component, bits)], frame bits, quantisation n, lerped)
# Bit fields are taken least-significant first; a field spanning elements keeps the earlier element's bits high.
_LAYOUT = {
    3: (16, None, None, None, None, False),            # 3 x f32 + u32 frame
    4: (8, None, None, None, 16, True),                # 3 x u16 + u16 frame
    5: (4, None, None, None, 8, True),                 # 3 x u8 + u8 frame
    6: (8, "Q", [("w", 14), ("z", 14), ("y", 14), ("x", 14)], 8, None, False),
    7: (4, "I", [("w", 7), ("z", 7), ("y", 7), ("x", 7)], 4, 7, True),
    11: (4, "I", [("x", 14), ("w", 14)], 4, 14, True),
    12: (4, "I", [("y", 14), ("w", 14)], 4, 14, True),
    13: (4, "I", [("z", 14), ("w", 14)], 4, 14, True),
    14: (6, "H", [("x", 11), ("y", 11), ("z", 11), ("w", 11)], 4, 11, True),
    15: (5, "B", [("x", 9), ("y", 9), ("z", 9), ("w", 9)], 4, 9, True),
}
_AXIS = {"x": 0, "y": 1, "z": 2, "w": 3}


def _bits(elements, width, counts):
    """Successive fields from an element array (see module notes for the cross-element order)."""
    arr, left, out = list(elements), width, []
    for count in counts:
        val, need, i, take = 0, count, 0, min(left, count)
        while need > 0:
            val = (val << take) | (arr[i] & ((1 << take) - 1))
            need -= take
            i += 1
            take = min(width, need)
        skip = count
        while skip > 0:
            n = min(skip, left)
            left -= n
            skip -= n
            if left == 0:
                arr, left = arr[1:], width
            else:
                arr[0] >>= n
        out.append(val)
    return out


def _norm(v, n):
    return (v - 8) / ((1 << n) - 1 - 7 - 8)


def _signed14(v):
    if v & (1 << 13):
        return -(((v & 0x3FFF) ^ 0x3FFF) + 1) / (1 << 13)
    return v / ((1 << 13) - 1)


@dataclass
class Track:
    buffer_type: int
    usage: int
    bone: int
    basis: tuple
    keys: list = field(default_factory=list)  # [(frame, (x, y, z, w))]


@dataclass
class Motion:
    index: int
    frames: int
    loop_frame: int
    end_translation: tuple
    end_rotation: tuple
    flags: int
    timl_offset: int
    tracks: list


def _keys(data, t_type, offset, size, mult, add):
    if t_type not in _LAYOUT:
        raise ValueError(f"unknown LMT buffer type {t_type}")
    step, fmt, comps, fbits, n, lerped = _LAYOUT[t_type]
    out, frame = [], 1
    for k in range(size // step):
        raw = data[offset + k * step: offset + (k + 1) * step]
        if t_type == 3:
            x, y, z, dur = struct.unpack("<fffI", raw)
            v = [x, y, z, 0.0]
        elif t_type in (4, 5):
            f = "<HHHH" if t_type == 4 else "<BBBB"
            x, y, z, dur = struct.unpack(f, raw)
            v = [_norm(x, n), _norm(y, n), _norm(z, n), 0.0]
        else:
            width = struct.calcsize(fmt) * 8
            elems = struct.unpack("<" + fmt * (len(raw) // struct.calcsize(fmt)), raw)
            vals = _bits(elems, width, [c for _, c in comps] + [fbits])
            dur = vals[-1]
            v = [0.0, 0.0, 0.0, 0.0]
            for (axis, _), raw_v in zip(comps, vals):
                v[_AXIS[axis]] = min(1.0, 2 * _signed14(raw_v)) if t_type == 6 else _norm(raw_v, n)
        if lerped:
            v = [v[i] * mult[i] + add[i] for i in range(4)]
        out.append((frame, tuple(v)))
        frame += dur
    return out


def read(path):
    """(version, {motion: Motion}). Decoding a bank takes many seconds: kept pickled under extracted/mhw/cache/lmt."""
    import hashlib
    import pickle
    from pathlib import Path
    data = open(path, "rb").read()
    here = Path(__file__).resolve()
    code = here.read_bytes() + (here.parent / "mhw_mirror.py").read_bytes()
    cache = here.parents[2] / "extracted/mhw/cache/lmt" / f"{Path(path).stem}_{hashlib.sha1(data + code).hexdigest()[:16]}.pkl"
    if cache.exists():
        return pickle.loads(cache.read_bytes())
    out = _read(path, data)
    cache.parent.mkdir(parents=True, exist_ok=True)
    import os
    tmp = cache.with_suffix(f".{os.getpid()}.tmp")
    tmp.write_bytes(pickle.dumps(out, 4))
    os.replace(tmp, cache)
    return out


def _read(path, data):
    if data[:4] != b"LMT\0":
        raise ValueError(f"{path}: not an LMT")
    version, count = struct.unpack_from("<HH", data, 4)
    offsets = struct.unpack_from(f"<{count}Q", data, 0x10)
    motions = {}
    for index, off in enumerate(offsets):
        if not off:
            continue
        (track_off, track_count, frames, loop_frame) = struct.unpack_from("<QIIi", data, off)
        end_t = struct.unpack_from("<4f", data, off + 32)
        end_r = struct.unpack_from("<4f", data, off + 48)
        flags, flags2 = data[off + 64], data[off + 67]
        timl = struct.unpack_from("<Q", data, off + 88)[0]
        tracks = []
        for t in range(track_count):
            p = track_off + 48 * t
            b_type, usage, _joint, _u = struct.unpack_from("<BBBB", data, p)
            bone, _weight, b_size, b_off = struct.unpack_from("<ifiq", data, p + 4)
            basis = struct.unpack_from("<4f", data, p + 24)
            lerp_off = struct.unpack_from("<q", data, p + 40)[0]
            mult, add = (struct.unpack_from("<4f", data, lerp_off), struct.unpack_from("<4f", data, lerp_off + 16)) \
                if lerp_off else ((1, 1, 1, 1), (0, 0, 0, 0))
            track = Track(b_type, usage, bone, basis)
            if b_off and b_size:
                track.keys = _keys(data, b_type, b_off, b_size, mult, add)
            if bone == -1 and usage % 3 in (0, 1):
                track.keys.append((frames + 1, end_r if usage % 3 == 0 else end_t))
            tracks.append(track)
        motions[index] = Motion(index, frames, loop_frame, end_t, end_r, flags | flags2 << 8, timl, tracks)
    import mhw_mirror  # monster banks: motions flagged as mirrored twins
    mhw_mirror.apply(motions, path)
    return version, motions


def sample(track, frame):
    """Track value at a (fractional) frame: linear between keys, nlerp for rotations, held past the ends."""
    keys = track.keys
    if frame <= 0 or not keys:
        return np.array(track.basis)
    if frame >= keys[-1][0]:
        return np.array(keys[-1][1])
    i = bisect.bisect_left(keys, frame, key=lambda k: k[0])
    f1, v1 = keys[i]
    f0, v0 = keys[i - 1] if i else (0, track.basis)
    w = 0.0 if f1 == f0 else (frame - f0) / (f1 - f0)
    a, b = np.array(v0), np.array(v1)
    if track.usage % 3 == 0:
        if np.dot(a, b) < 0:
            b = -b
        q = a * (1 - w) + b * w
        return q / (np.linalg.norm(q) or 1)
    return a * (1 - w) + b * w


if __name__ == "__main__":
    import sys
    for p in sys.argv[1:]:
        ver, motions = read(p)
        types = sorted({t.buffer_type for m in motions.values() for t in m.tracks})
        print(f"{p}: v{ver}, {len(motions)} motions, buffer types {types}, frames "
              f"{min(m.frames for m in motions.values())}-{max(m.frames for m in motions.values())}")
