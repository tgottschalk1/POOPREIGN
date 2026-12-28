"""Decode Havok hkaSplineCompressedAnimation payloads exported by ds1_anim_export/sekiro_anim_export (clip JSON).

    from hk_spline import decode_clip;  frames = decode_clip(clip_json, frame)   # {track: (t, q, s)}

Used to inspect/override bone tracks (e.g. props Sekiro moves with physics). Quantizations: POLAR32, THREECOMP40,
THREECOMP48, THREECOMP24, STRAIGHT16, UNCOMPRESSED; position/scale 8/16-bit. B-spline evaluation by de Boor.
"""
import base64
import math
import struct

ROT_SIZE = {0: 4, 1: 5, 2: 6, 3: 3, 4: 2, 5: 16}
ROT_ALIGN = {0: 4, 1: 1, 2: 2, 3: 1, 4: 2, 5: 4}


class Reader:
    def __init__(self, data, offset):
        self.d, self.o = data, offset

    def u8(self):
        v = self.d[self.o]; self.o += 1; return v

    def u16(self):
        v = struct.unpack_from("<H", self.d, self.o)[0]; self.o += 2; return v

    def f32(self):
        v = struct.unpack_from("<f", self.d, self.o)[0]; self.o += 4; return v

    def align(self, n):
        self.o = (self.o + n - 1) // n * n

    def take(self, n):
        v = self.d[self.o:self.o + n]; self.o += n; return v


def _quat(kind, b):
    if kind == 5:
        return struct.unpack("<4f", b)
    if kind == 1:  # THREECOMP40
        val = int.from_bytes(b, "little")
        mask, fractal = (1 << 12) - 1, 0.000345436
        c = [((val >> (12 * i)) & mask) - (mask >> 1) for i in range(3)]
        c = [x * fractal for x in c]
        shift, sign = (val >> 36) & 3, (val >> 38) & 1
    elif kind == 2:  # THREECOMP48
        x, y, z = struct.unpack("<3H", b)
        fractal = 0.000043161
        shift = ((y >> 14) & 2) | ((x >> 15) & 1)
        sign = z >> 15
        c = [((v & 0x7FFF) - 16383) * fractal for v in (x, y, z)]
    elif kind == 3:  # THREECOMP24
        val = int.from_bytes(b, "little")
        mask, fractal = (1 << 7) - 1, 0.7071067811865476 / 63
        c = [(((val >> (7 * i)) & mask) - 63) * fractal for i in range(3)]
        shift, sign = (val >> 21) & 3, (val >> 23) & 1
    elif kind == 0:  # POLAR32
        val = struct.unpack("<I", b)[0]
        r_mask, r_frac = (1 << 10) - 1, 1.0 / ((1 << 10) - 1)
        phi_frac = math.pi / 2 / 511
        rot_r = val >> 18 & r_mask
        phi_theta = val & 0x3FFFF
        phi = int(math.sqrt(phi_theta)) if phi_theta else 0
        theta = 0.0
        if phi > 0:
            theta = (math.pi / 4) * (phi_theta - phi * phi) / phi
            phi = phi_frac * phi
        r = 1 - (rot_r * r_frac) ** 2
        r = math.sqrt(max(0.0, 1 - r * r)) if False else rot_r * r_frac
        w = 1 - r * r
        s = math.sin(phi)
        q = [s * math.cos(theta), s * math.sin(theta), math.cos(phi)]
        q = [v * math.sqrt(max(0.0, 1 - w * w)) for v in q] + [w]
        signs = val >> 28
        return tuple(-v if signs >> i & 1 else v for i, v in enumerate(q))
    else:
        raise NotImplementedError(f"rotation quantization {kind}")
    w = math.sqrt(max(0.0, 1 - sum(v * v for v in c)))
    if sign:
        w = -w
    c.insert(shift, w)
    return tuple(c)


def _deboor(knots, degree, points, u):
    n = len(points) - 1
    span = degree
    while span < n and knots[span + 1] <= u:
        span += 1
    d = [list(points[j + span - degree]) for j in range(degree + 1)]
    for r in range(1, degree + 1):
        for j in range(degree, r - 1, -1):
            i = j + span - degree
            denom = knots[i + degree + 1 - r] - knots[i]
            a = 0.0 if denom == 0 else (u - knots[i]) / denom
            d[j] = [(1 - a) * p0 + a * p1 for p0, p1 in zip(d[j - 1], d[j])]
    return d[degree]


def _vector(r, mask_types, quant, default):
    spline = mask_types & 0xF0
    if spline:
        count, degree = r.u16(), r.u8()
        knots = list(r.take(count + degree + 2))
        r.align(4)
        ranges, statics = [], {}
        for axis in range(3):
            if mask_types & (0x10 << axis):
                ranges.append((axis, r.f32(), r.f32()))
            elif mask_types & (0x01 << axis):
                statics[axis] = r.f32()
        points = []
        for _ in range(count + 1):
            p = list(default)
            for i, (axis, lo, hi) in enumerate(ranges):
                q = r.u8() / 255 if quant == 0 else r.u16() / 65535
                p[axis] = lo + (hi - lo) * q
            for axis, v in statics.items():
                p[axis] = v
            points.append(p)
        r.align(4)
        return ("spline", knots, degree, points)
    value = list(default)
    for axis in range(3):
        if mask_types & (0x01 << axis):
            value[axis] = r.f32()
    r.align(4)
    return ("static", value)


def _rotation(r, mask_types, quant):
    if mask_types & 0xF0:
        count, degree = r.u16(), r.u8()
        knots = list(r.take(count + degree + 2))
        r.align(ROT_ALIGN[quant])
        points = [_quat(quant, r.take(ROT_SIZE[quant])) for _ in range(count + 1)]
        r.align(4)
        return ("spline", knots, degree, points)
    if mask_types & 0x0F:
        r.align(ROT_ALIGN[quant])
        q = _quat(quant, r.take(ROT_SIZE[quant]))
        r.align(4)
        return ("static", q)
    r.align(4)
    return ("static", (0.0, 0.0, 0.0, 1.0))


def _eval(track, u):
    if track[0] == "static":
        return list(track[1])
    _, knots, degree, points = track
    return _deboor(knots, degree, points, u)


def decode_block(clip, block):
    data = base64.b64decode(clip["data_b64"])
    count = clip["numberOfTransformTracks"]
    r = Reader(data, clip["spline_lists"]["blockOffsets"][block])
    masks = [tuple(r.take(4)) for _ in range(count)]
    r.align(4)
    tracks = []
    for quant, pos, rot, scl in masks:
        p = _vector(r, pos, quant & 3, (0.0, 0.0, 0.0))
        q = _rotation(r, rot, (quant >> 2) & 0xF)
        s = _vector(r, scl, (quant >> 6) & 3, (1.0, 1.0, 1.0))
        tracks.append((p, q, s))
    return tracks


def decode_clip(clip, frame):
    """Local (translation, quaternion, scale) of every transform track at a frame index."""
    s = clip["spline"]
    block = min(frame // (s["maxFramesPerBlock"] - 1), s["numBlocks"] - 1)
    u = frame - block * (s["maxFramesPerBlock"] - 1)
    out = {}
    for i, (p, q, sc) in enumerate(decode_block(clip, block)):
        quat = _eval(q, u)
        norm = math.sqrt(sum(v * v for v in quat)) or 1
        out[i] = (_eval(p, u), [v / norm for v in quat], _eval(sc, u))
    return out
