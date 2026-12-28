"""DARK SOULS II (Scholar of the First Sin) morpheme animation clips (.nsa in /morpheme4/chr/cNNNN.anibnd.dcx).

Clean-room reader: the layout below was worked out from the owner's own DS2 files (field ranges checked over every
clip, decoded poses checked for continuity / loop closure / foot contact). No third-party animation SDK code is used.

A clip is a relocatable little-endian memory image; pointer fields are u64 file offsets (0 = none).

    0x18 u32 format (2)              0x28 f32 duration (s)          0x2c f32 sample rate (Hz)
    0x30 u32 channel sets            0x34 u32 frame sections        0x38 u32 channel sections
    0x3c u32 max compressed channels
    0x40 ptr unchanging pos map      0x48 ptr unchanging quat map   (map = u32 count, u16 anim channel per entry)
    0x50 ptr sampled pos maps        0x58 ptr sampled quat maps     (one map pointer per channel section)
    0x60 6 f32 pos means quantisation (offset xyz, scale xyz)
    0x78 u32 sampled pos quantisation sets                          0x7c u32 sampled quat quantisation sets
    0x80 ptr sampled pos quantisation                               0x88 ptr sampled quat quantisation
    0x90 ptr unchanging data         0x98 u32 max section size
    0xa0 ptr section start frames (frame sections + 1 u32)          0xa8 ptr section sizes (u32 per section)
    0xb0 ptr section data (u64 offset per section, frame major)     0xb8 ptr trajectory     0xc0 ptr channel names

    tools/.venv/Scripts/python.exe tools/ds2/nsa.py <clip.nsa>...   (header summary)
"""
import struct
import sys
from pathlib import Path


class Reader:
    def __init__(self, data):
        self.b = data

    def u16(self, o): return struct.unpack_from("<H", self.b, o)[0]
    def u32(self, o): return struct.unpack_from("<I", self.b, o)[0]
    def u64(self, o): return struct.unpack_from("<Q", self.b, o)[0]
    def f32(self, o): return struct.unpack_from("<f", self.b, o)[0]
    def f32s(self, o, n): return list(struct.unpack_from(f"<{n}f", self.b, o))
    def u16s(self, o, n): return list(struct.unpack_from(f"<{n}H", self.b, o))
    def u32s(self, o, n): return list(struct.unpack_from(f"<{n}I", self.b, o))


def channel_map(r, ptr):
    """[anim channel] of a compression -> animation channel map (u16 count, u16 entries)."""
    if not ptr:
        return []
    return r.u16s(ptr + 2, r.u16(ptr))


def header(data):
    r = Reader(data)
    h = {"format": r.u32(0x18), "duration": r.f32(0x28), "rate": r.f32(0x2c), "channels": r.u32(0x30),
         "frame_sections": r.u32(0x34), "channel_sections": r.u32(0x38), "max_comp": r.u32(0x3c)}
    h["unchanging_pos"] = channel_map(r, r.u64(0x40))
    h["unchanging_quat"] = channel_map(r, r.u64(0x48))
    cs = h["channel_sections"]
    h["sampled_pos"] = [channel_map(r, r.u64(r.u64(0x50) + 8 * i)) for i in range(cs)] if r.u64(0x50) else []
    h["sampled_quat"] = [channel_map(r, r.u64(r.u64(0x58) + 8 * i)) for i in range(cs)] if r.u64(0x58) else []
    h["pos_means_q"] = r.f32s(0x60, 6)
    h["pos_qsets"], h["quat_qsets"] = r.u32(0x78), r.u32(0x7c)
    h["pos_q"] = [r.f32s(r.u64(0x80) + 24 * i, 6) for i in range(h["pos_qsets"])] if r.u64(0x80) else []
    h["quat_q"] = [r.f32s(r.u64(0x88) + 24 * i, 6) for i in range(h["quat_qsets"])] if r.u64(0x88) else []
    h["unchanging_ptr"] = r.u64(0x90)
    h["max_section_size"] = r.u32(0x98)
    fs = h["frame_sections"]
    h["section_starts"] = r.u32s(r.u64(0xa0), fs + 1) if r.u64(0xa0) else []
    h["section_sizes"] = r.u32s(r.u64(0xa8), fs * cs) if r.u64(0xa8) else []
    h["section_ptrs"] = [r.u64(r.u64(0xb0) + 8 * i) for i in range(fs * cs)] if r.u64(0xb0) else []
    h["trajectory_ptr"] = r.u64(0xb8)
    h["names_ptr"] = r.u64(0xc0)
    return h


def tan_quarter_to_quat(v):
    """(x, y, z, w) from a tan-quarter-angle rotation vector."""
    n = v[0] * v[0] + v[1] * v[1] + v[2] * v[2]
    k = 1.0 / (1.0 + n)
    return (2 * v[0] * k, 2 * v[1] * k, 2 * v[2] * k, (1 - n) * k)


def decode(data):
    """{"duration", "rate", "frames", "pos": [frame][channel] xyz, "quat": [frame][channel] xyzw} in anim channel order.

    Unchanging data (at 'unchanging_ptr'): u32 pos count, u32 quat count, pos quantisation (offset xyz, scale xyz),
    quat quantisation, u64 relative offsets of the pos / quat values (3 x u16 each, value = offset + q * scale).
    Section (one per frame section, single channel section): u32 frames, u32 pos channels, u32 quat channels, pad,
    u64 relative offsets of pos samples, pos channel info, quat samples, quat channel info. Pos sample = u32 with x in
    bits 21-31, y in 10-20, z in 0-9; quat sample = 3 x u16, frame stride padded to 4 bytes. Channel info = 3 x u8 mean
    + 3 x u8 quantisation set per axis, padded to groups of four channels. Value = mean + set offset + q * set scale;
    pos means use the header's pos means quantisation (offset + u8 * scale), quat means map u8 onto [-1, 1].
    Rotations are tan-quarter-angle vectors."""
    h = header(data)
    r = Reader(data)
    channels = h["channels"]
    frames = round(h["duration"] * h["rate"]) + 1
    pos = [[None] * channels for _ in range(frames)]
    quat = [[None] * channels for _ in range(frames)]
    u = h["unchanging_ptr"]
    if u:
        pq, qq = r.f32s(u + 8, 6), r.f32s(u + 32, 6)
        pp, qp = u + r.u64(u + 56), u + r.u64(u + 64)
        for i, c in enumerate(h["unchanging_pos"]):
            v = [pq[k] + r.u16(pp + 6 * i + 2 * k) * pq[3 + k] for k in range(3)]
            for f in range(frames):
                pos[f][c] = v
        for i, c in enumerate(h["unchanging_quat"]):
            q = tan_quarter_to_quat([qq[k] + r.u16(qp + 6 * i + 2 * k) * qq[3 + k] for k in range(3)])
            for f in range(frames):
                quat[f][c] = q
    if h["channel_sections"] > 1:
        raise NotImplementedError("several channel sections")
    mq = h["pos_means_q"]
    for si in range(h["frame_sections"]):
        s = h["section_ptrs"][si]
        start = h["section_starts"][si]
        nf, npos, nq = r.u32(s), r.u32(s + 4), r.u32(s + 8)
        pd, pi, qd, qi = (s + r.u64(s + 0x10 + 8 * k) for k in range(4))
        stride = (nq * 6 + 3) // 4 * 4
        for j, c in enumerate(h["sampled_pos"][0]):
            info = data[pi + 6 * j:pi + 6 * j + 6]
            sets = [h["pos_q"][info[3 + k]] for k in range(3)]
            base = [mq[k] + info[k] * mq[3 + k] + sets[k][k] for k in range(3)]
            for f in range(nf):
                w = r.u32(pd + 4 * (f * npos + j))
                q = ((w >> 21) & 0x7ff, (w >> 10) & 0x7ff, w & 0x3ff)
                if start + f < frames:
                    pos[start + f][c] = [base[k] + q[k] * sets[k][3 + k] for k in range(3)]
        for j, c in enumerate(h["sampled_quat"][0]):
            info = data[qi + 6 * j:qi + 6 * j + 6]
            sets = [h["quat_q"][info[3 + k]] for k in range(3)]
            base = [-1 + info[k] * 2 / 255 + sets[k][k] for k in range(3)]
            for f in range(nf):
                q = struct.unpack_from("<3H", data, qd + f * stride + 6 * j)
                if start + f < frames:
                    quat[start + f][c] = tan_quarter_to_quat([base[k] + q[k] * sets[k][3 + k] for k in range(3)])
    return {"duration": h["duration"], "rate": h["rate"], "frames": frames, "pos": pos, "quat": quat}


def rig(nmb):
    """[(name, parent index)] of the morpheme rig inside a character's network (.nmb): u32 bone count at 0x120, i32
    parents at 0x130, u32 name offsets right before the name block (first name 'CharacterWorldSpaceTM'). Bone 0 is the
    world-space root no clip animates: clip channel c drives rig bone c + 1."""
    r = Reader(nmb)
    n = r.u32(0x120)
    names_at = nmb.find(b"CharacterWorldSpaceTM\0")
    if not 0 < n < 1024 or names_at < 0:
        raise ValueError("no morpheme rig at 0x120")
    parents = [struct.unpack_from("<i", nmb, 0x130 + 4 * i)[0] for i in range(n)]
    offsets = r.u32s(names_at - 4 * n, n)
    if parents[0] != -1 or any(not -1 <= p < i for i, p in enumerate(parents)) or offsets[0] != 0:
        raise ValueError("morpheme rig tables failed validation")
    names = [nmb[names_at + o:nmb.index(b"\0", names_at + o)].decode("ascii") for o in offsets]
    return list(zip(names, parents))


def trajectory(data):
    """Per-frame trajectory positions (clip space) of the clip's trajectory block, or None.

    Block (at 'trajectory_ptr'): 0x20 f32 rate, 0x24 u32 frames, 0x28 pos offset xyz, 0x34 pos scale xyz, 0x40 a constant
    rotation (xyzw), 0x58 u64 relative offset of one packed u32 per frame (x bits 21-31, y 10-20, z 0-9; value = offset +
    q * scale), the same packing as sampled section positions. Most DS2 characters keep their locomotion travel only here
    (the Pursuer also animates his 'Character' channel); the rotation track (turn clips) is not read yet."""
    h = header(data)
    t = h["trajectory_ptr"]
    if not t or t + 0x60 > len(data):
        return None
    r = Reader(data)
    frames = r.u32(t + 0x24)
    off, scale = r.f32s(t + 0x28, 3), r.f32s(t + 0x34, 3)
    rel = r.u64(t + 0x58)
    if not rel or not 0 < frames < 100000 or t + rel + 4 * frames > len(data):
        return None
    out = []
    for f in range(frames):
        w = r.u32(t + rel + 4 * f)
        q = ((w >> 21) & 0x7ff, (w >> 10) & 0x7ff, w & 0x3ff)
        out.append(tuple(off[k] + q[k] * scale[k] for k in range(3)))
    return out


# morpheme clip space -> FLVER / Havok space: y and z swap (a reflection; rotation vector part as an axial vector)
def to_flver_pos(t):
    return (t[0], t[2], t[1])


def to_flver_quat(q):
    return (-q[0], -q[2], -q[1], q[3])


if __name__ == "__main__":
    for p in sys.argv[1:]:
        h = header(Path(p).read_bytes())
        print(Path(p).name, {k: (v if not isinstance(v, list) or len(v) < 8 else f"[{len(v)}]") for k, v in h.items()})
