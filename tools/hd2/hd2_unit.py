"""HELLDIVERS 2 (Stingray) unit, geometry_group, bones and animation readers.

Our own Python readers, written from the formats as documented by filediver's source (xypwn/filediver, BSD-3-Clause:
stingray/unit/unit.go, stingray/unit/geometry_group/geometry_group.go, stingray/bones/bones.go,
stingray/animation/animation.go, stingray/unit/packed_normal.go, extractor/geometry/extractor.go); nothing of it runs.

    tools/.venv/Scripts/python.exe tools/hd2/hd2_unit.py dump <unit path>        # joints, meshes, layouts, materials

Space: Stingray is right-handed, Z up. Joint matrices are the bind pose in the unit's space (row-major on disk,
transposed into column vectors as filediver does). Mesh vertices of a geometry group are in their mesh node's space and
are placed by that node's matrix (the joint under "game_mesh" named like the mesh, else the mesh header's transform
index). Skin indices go through the mesh's skeleton map: vertex index -> remap list of the mesh group -> map bone
indices -> unit joint. Animation track i is the joint whose name hash is the animation's bones file entry i.
"""
import argparse
import math
from pathlib import Path
import struct
import sys

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import hd2_archive as ar  # noqa: E402

H = ar.murmur64a


def th(name):
    return H(name) >> 32


# ---------------------------------------------------------------- unit
class Joint:
    __slots__ = ("index", "parent", "name_hash", "matrix", "children", "name")


class MeshInfo:
    def __init__(self, name_hash, layout, materials, groups, transform_idx=-1, skeleton_map=-1, aabb=None):
        self.name_hash, self.layout, self.materials, self.groups = name_hash, layout, materials, groups
        self.transform_idx, self.skeleton_map, self.aabb = transform_idx, skeleton_map, aabb


def read_layout(b, o):
    """MeshLayout (unit.go): 16 items (type, format, layer, 8 unk), counts, vertex / index offsets in the GPU data."""
    items = [struct.unpack_from("<III", b, o + 8 + 20 * i) for i in range(16)]
    n_items, = struct.unpack_from("<I", b, o + 8 + 320)
    p = o + 8 + 320 + 4 + 4 + 4 + 12
    n_vert, stride = struct.unpack_from("<II", b, p)
    p += 8 + 16 + 4 + 12
    n_idx, = struct.unpack_from("<I", b, p)
    p += 4 + 20
    v_off, v_size, i_off, i_size = struct.unpack_from("<IIII", b, p)
    return {"items": items[:n_items], "vertices": n_vert, "stride": stride, "indices": n_idx,
            "vertex_offset": v_off, "vertex_size": v_size, "index_offset": i_off, "index_size": i_size}


GROUP = "<IIIIII"  # material idx, vertex offset, vertices, index offset, indices, group idx


def read_unit(b):
    hdr = struct.unpack_from("<8xQQQQ8x" + "I" * 4 + "12x" + "II4x" + "IIIII4xI", b, 0)
    bones_h, geo_h, _, sm_h = hdr[:4]
    lod_off, joint_off, light_off, _, _, _, skel_off, layout_off, meshdata_off, meshinfo_off, terrain_off, mat_off = hdr[4:]
    u = {"bones": bones_h, "geometry_group": geo_h, "state_machine": sm_h, "joints": [], "skeleton_maps": [],
         "layouts": [], "meshes": [], "group_bones": [], "materials": {}}
    if skel_off:
        n, = struct.unpack_from("<I", b, skel_off)
        offs = struct.unpack_from(f"<{n}I", b, skel_off + 4)
        for so in offs:
            base = skel_off + so
            count, m_off, i_off, r_off = struct.unpack_from("<IIII", b, base)
            mats = np.frombuffer(b, "<f4", 16 * count, base + m_off).reshape(count, 4, 4)
            idx = list(struct.unpack_from(f"<{count}I", b, base + i_off))
            rn, = struct.unpack_from("<I", b, base + r_off)
            remap = []
            for k in range(rn):
                d_off, d_n = struct.unpack_from("<II", b, base + r_off + 4 + 8 * k)
                remap.append(list(struct.unpack_from(f"<{d_n}I", b, base + r_off + d_off)))
            u["skeleton_maps"].append({"matrices": mats, "bone_indices": idx, "remap": remap})
    if joint_off:
        n, = struct.unpack_from("<I", b, joint_off)
        p = joint_off + 16
        p += n * (36 + 12 + 12 + 4)            # JointTransform: mat3, translation, scale, skew
        mats = np.frombuffer(b, "<f4", 16 * n, p).reshape(n, 4, 4)
        p += 64 * n
        jmap = [struct.unpack_from("<HH", b, p + 4 * i) for i in range(n)]
        p += 4 * n
        hashes = struct.unpack_from(f"<{n}I", b, p)
        for i in range(n):
            j = Joint()
            j.index, j.parent, j.name_hash = i, jmap[i][1], hashes[i]
            j.matrix = mats[i].T.astype(np.float64)  # column vectors (filediver Mat4FromRows(...).Transpose())
            j.children, j.name = [], None
            u["joints"].append(j)
        for j in u["joints"]:
            if j.parent != j.index:
                u["joints"][j.parent].children.append(j.index)
    if layout_off:
        n, = struct.unpack_from("<I", b, layout_off)
        offs = struct.unpack_from(f"<{n}I", b, layout_off + 4)
        u["layouts"] = [read_layout(b, layout_off + o) for o in offs]
    if meshinfo_off:
        n, = struct.unpack_from("<I", b, meshinfo_off)
        offs = struct.unpack_from(f"<{n}I", b, meshinfo_off + 4)
        u["group_bones"] = list(struct.unpack_from(f"<{n}I", b, meshinfo_off + 4 + 4 * n))
        for o in offs:
            base = meshinfo_off + o
            mn = struct.unpack_from("<8x6ffIIIIIii40xII8xII", b, base)
            aabb, (_, _, name, _, tidx, _, smap, lidx, n_mat, m_off, n_grp, g_off) = mn[:6], mn[6:]
            mats = list(struct.unpack_from(f"<{n_mat}I", b, base + m_off))
            groups = [struct.unpack_from(GROUP, b, base + g_off + 24 * k) for k in range(n_grp)]
            u["meshes"].append(MeshInfo(name, lidx, mats, groups, tidx, smap, aabb))
    if mat_off:
        n, = struct.unpack_from("<I", b, mat_off)
        keys = struct.unpack_from(f"<{n}I", b, mat_off + 4)
        vals = struct.unpack_from(f"<{n}Q", b, mat_off + 4 + 4 * n)
        u["materials"] = dict(zip(keys, vals))
    return u


def read_geometry_group(b):
    """geometry_group: unit hash -> (mesh names, mesh headers); shared mesh layouts (vertex / index data in its GPU)."""
    _, n_models, layout_list = struct.unpack_from("<QII", b, 0)
    entries = [struct.unpack_from("<QQ", b, 16 + 16 * i) for i in range(n_models)]
    offs = struct.unpack_from(f"<{n_models}I", b, 16 + 16 * n_models)
    infos = {}
    for (_, unit_h), off in zip(entries, offs):
        count, = struct.unpack_from("<I", b, off)
        names = list(struct.unpack_from(f"<{count}I", b, off + 4))
        item_offs = struct.unpack_from(f"<{count}I", b, off + 4 + 4 * count)
        heads = []
        for name, io_ in zip(names, item_offs):
            base = off + io_
            lidx, = struct.unpack_from("<I", b, base)
            hc, ho = struct.unpack_from("<II", b, base + 24)
            gc, go = struct.unpack_from("<II", b, base + 40)
            mats = list(struct.unpack_from(f"<{hc}I", b, base + ho))
            groups = [struct.unpack_from(GROUP, b, base + go + 24 * k) for k in range(gc)]
            heads.append(MeshInfo(name, lidx, mats, groups))
        infos[unit_h] = heads
    n, = struct.unpack_from("<I", b, layout_list)
    loffs = struct.unpack_from(f"<{n}I", b, layout_list + 4)
    layouts = [read_layout(b, layout_list + o) for o in loffs]
    return infos, layouts


# ---------------------------------------------------------------- vertices
def f16(b, o, n):
    return np.frombuffer(b, "<f2", n, o).astype(np.float64)


def decode_octahedral(x, y):
    z = 1 - abs(x) - abs(y)
    if z < 0:
        x, y = (1 - abs(y)) * math.copysign(1, x), (1 - abs(x)) * math.copysign(1, y)
    v = np.array([x, y, z])
    return v / (np.linalg.norm(v) or 1)


def decode_packed_normal(v):
    """Octahedral normal + diamond-encoded tangent rotation (packed_normal.go)."""
    r10, g10, b10, a2 = v & 0x3FF, (v >> 10) & 0x3FF, (v >> 20) & 0x3FF, (v >> 30) & 3
    n = decode_octahedral(r10 * (2 / 1023) - 1, g10 * (2 / 1023) - 1)
    rot = b10 / 1023
    c = np.array([4 * rot - 1, abs(4 * rot - 1) - 1]) if rot < 0.5 else np.array([3 - 4 * rot, 1 - abs(3 - 4 * rot)])
    c /= np.linalg.norm(c) or 1
    choice = abs(n[2]) < abs(n[1])
    if abs(abs(n[0]) - 1) < 1e-6:
        choice = not choice
    if choice:
        base, sign = np.array([n[1], -n[0], 0.0]), 1.0
    else:
        base, sign = np.array([n[2], 0.0, -n[0]]), -1.0
    base /= np.linalg.norm(base) or 1
    t = base * c[0] + np.cross(base, n) * c[1]
    return n, np.array([*t, sign]), a2 == 3


def read_vertices(gpu, layout, first, count):
    """Vertices [first, first + count) of a layout: positions, normals, tangents, uv0, bone ids / weights (first layer)."""
    out = {"positions": [], "normals": [], "tangents": [], "uvs": [], "bone_ids": [], "weights": []}
    stride, base = layout["stride"], layout["vertex_offset"]
    for i in range(first, first + count):
        o = base + i * stride
        has = set()
        for typ, fmt, layer in layout["items"]:
            if typ == 0:  # position [3]f32
                out["positions"].append(struct.unpack_from("<3f", gpu, o))
                o += 12
            elif typ == 1:  # normal
                if fmt == 30:
                    n, t, _ = decode_packed_normal(struct.unpack_from("<I", gpu, o)[0])
                    o += 4
                else:  # [4]f16
                    n = f16(gpu, o, 4)[:3]
                    t = None
                    o += 8
                out["normals"].append(n)
                out["tangents"].append(t)
            elif typ in (2, 3):  # [4]f16 (unused)
                o += 8
            elif typ == 4:  # uv
                if fmt == 33:
                    uv = tuple(f16(gpu, o, 2))
                    o += 4
                else:
                    uv = struct.unpack_from("<2f", gpu, o)
                    o += 8
                if layer == 0:
                    out["uvs"].append(uv)
            elif typ == 5:  # colour rgba8
                o += 4
            elif typ == 7:  # weights
                if fmt == 35:
                    w = list(f16(gpu, o, 4)); o += 8
                elif fmt == 29:
                    v, = struct.unpack_from("<I", gpu, o); o += 4
                    w = [(v & 0x3FF) / 1023, ((v >> 10) & 0x3FF) / 1023, ((v >> 20) & 0x3FF) / 1023, 0.0]
                elif fmt == 33:
                    w = [*f16(gpu, o, 2), 0.0, 0.0]; o += 4
                elif fmt == 0:
                    w = [struct.unpack_from("<f", gpu, o)[0], 0, 0, 0]; o += 4
                else:
                    raise ValueError(f"weight format {fmt}")
                if 7 not in has:
                    out["weights"].append(w)
                has.add(7)
            elif typ == 6:  # bone ids
                if fmt == 28:
                    ids = list(gpu[o:o + 4]); o += 4
                elif fmt == 24:
                    ids = list(struct.unpack_from("<4I", gpu, o)); o += 16
                else:
                    raise ValueError(f"bone index format {fmt}")
                if layer == 0:
                    out["bone_ids"].append(ids)
            else:
                raise ValueError(f"vertex item type {typ}")
    return out


def read_indices(gpu, layout, first, count):
    width = layout["index_size"] // max(1, layout["indices"])
    o = layout["index_offset"] + first * width
    return np.frombuffer(gpu, "<u2" if width == 2 else "<u4", count, o).astype(np.int64)


# ---------------------------------------------------------------- bones / animation
def read_bones(b):
    """bones file: count, float count, floats, name hashes (thin), ints, null-terminated names."""
    count, n_f = struct.unpack_from("<II", b, 0)
    p = 8 + 4 * n_f
    hashes = list(struct.unpack_from(f"<{count}I", b, p))
    p += 4 * count + 4 * n_f
    names = []
    for _ in range(count):
        e = b.index(b"\0", p)
        names.append(b[p:e].decode("utf-8", "replace"))
        p = e + 1
    return hashes, names


QUAT_MAG = 0.75


def _pk(v):
    return (float(np.int32(v) - 512) / 512.0) * QUAT_MAG


def packed_quat(p):
    a, b_, c, largest = _pk((p & 0xFFC) >> 2), _pk((p & 0x3FF000) >> 12), _pk((p & 0xFFC00000) >> 22), p & 3
    big = math.sqrt(max(0.0, 1 - a * a - b_ * b_ - c * c))
    if largest == 0:
        return (big, a, b_, c)
    if largest == 1:
        return (c, big, a, b_)
    if largest == 2:
        return (b_, c, big, a)
    return (a, b_, c, big)  # x, y, z, w


def dec_pos(v):
    return tuple((x - 32767.0) * (10.0 / 32767.0) for x in v)


def read_animation(b):
    """-> {length, bones, beats [(time, thin hash)], initial [(pos, quat xyzw, scale, additive)], keys {bone: {p/r/s: [(t, v)]}}}."""
    _, n_bones, length, _, n_hash, n_beat = struct.unpack_from("<IIfIII", b, 0)
    p = 24 + 8 * n_hash
    beats = [struct.unpack_from("<fI", b, p + 8 * i) for i in range(n_beat)]
    p += 8 * n_beat + 2
    nbytes = math.ceil(n_bones * 3 / 8)
    nbytes += nbytes % 2
    bits = b[p:p + nbytes]
    p += nbytes
    comp = [[bool(bits[(3 * k + j) // 8] & (1 << ((3 * k + j) % 8))) for j in range(3)] for k in range(n_bones)]
    initial = []
    for cp, cr, cs in comp:
        if cp:
            pos = dec_pos(struct.unpack_from("<3H", b, p)); p += 6
        else:
            pos = struct.unpack_from("<3f", b, p); p += 12
        if cr:
            rot = packed_quat(struct.unpack_from("<I", b, p)[0]); p += 4
        else:
            rot = struct.unpack_from("<4f", b, p); p += 16
        if cs:
            raw = np.frombuffer(b, "<f2", 3, p).astype(np.float64); p += 6
            additive = bool(np.isnan(raw).any())
            scl = tuple(1.0 if math.isnan(x) else 1.0 + x for x in raw)
        else:
            raw = struct.unpack_from("<3f", b, p); p += 12
            additive = any(math.isnan(x) for x in raw)
            scl = tuple(1.0 if math.isnan(x) else x for x in raw)
        initial.append((pos, rot, scl, additive))
    p += 4 * n_hash
    keys = {}
    while True:
        kind, = struct.unpack_from("<H", b, p); p += 2
        etype = (kind & 0xC000) >> 14
        if etype == 0:
            if kind == 3:
                break
            bone, t = struct.unpack_from("<If", b, p); p += 8
            if kind == 4:
                v = struct.unpack_from("<3f", b, p); p += 12; ch = "p"
            elif kind == 5:
                v = struct.unpack_from("<4f", b, p); p += 16; ch = "r"
            elif kind == 6:
                v = struct.unpack_from("<3f", b, p); p += 12; ch = "s"
            else:  # 2: timestamp marker (no data)
                continue
        else:
            bone = (kind & 0x3FF0) >> 4
            lo, = struct.unpack_from("<H", b, p); p += 2
            t = (((kind & 0xF) << 16) | lo) / 1000.0
            if etype == 2:
                v = dec_pos(struct.unpack_from("<3H", b, p)); p += 6; ch = "p"
            elif etype == 3:
                v = packed_quat(struct.unpack_from("<I", b, p)[0]); p += 4; ch = "r"
            else:
                raw = np.frombuffer(b, "<f2", 3, p).astype(np.float64); p += 6
                v = tuple(1.0 if math.isnan(x) else 1.0 + x for x in raw); ch = "s"
        keys.setdefault(bone, {}).setdefault(ch, []).append((t, v))
    return {"length": length, "bones": n_bones, "beats": beats, "initial": initial, "keys": keys}


def slerp(a, b_, u):
    a, b_ = np.asarray(a, float), np.asarray(b_, float)
    d = float(np.dot(a, b_))
    if d < 0:
        b_, d = -b_, -d
    if d > 0.9995:
        q = a + (b_ - a) * u
    else:
        th_ = math.acos(d)
        q = (math.sin((1 - u) * th_) * a + math.sin(u * th_) * b_) / math.sin(th_)
    return q / (np.linalg.norm(q) or 1)


def sample_track(keys, t, initial, rot=False):
    """Value of a key track at time t (keys start at the initial state at 0; linear / slerp)."""
    pts = [(0.0, initial)] + sorted(keys or [], key=lambda k: k[0])
    if t <= pts[0][0]:
        return np.asarray(pts[0][1], float)
    for (t0, v0), (t1, v1) in zip(pts, pts[1:]):
        if t <= t1:
            u = 0.0 if t1 <= t0 else (t - t0) / (t1 - t0)
            return slerp(v0, v1, u) if rot else np.asarray(v0, float) + (np.asarray(v1, float) - np.asarray(v0, float)) * u
    return np.asarray(pts[-1][1], float)


def read_state_machine(b):
    """state_machine (state_machine.go): layers of states; each state: name, type, loop, additive, its animations and
    the events that leave it (event thin hash -> target state index in the layer, blend time)."""
    raw = struct.unpack_from("<15I", b, 0)
    groups_off, n_events, events_off = raw[2], raw[3], raw[4]
    event_names = list(struct.unpack_from(f"<{n_events}I", b, events_off)) if events_off else []
    layers = []
    if groups_off:
        n, = struct.unpack_from("<I", b, groups_off)
        for go in struct.unpack_from(f"<{n}I", b, groups_off + 4):
            base = groups_off + go
            magic, default, count = struct.unpack_from("<III", b, base)
            states = []
            for so in struct.unpack_from(f"<{count}I", b, base + 12):
                s = base + so
                name, typ, n_anim, anim_off, n_w, w_off, _, loop, additive, n_ev, ev_off, n_link, link_off = \
                    struct.unpack_from("<QIIIII I B3xB3x IIII", b, s)
                anims = list(struct.unpack_from(f"<{n_anim}Q", b, s + anim_off)) if anim_off else []
                weights = list(struct.unpack_from(f"<{n_w}f", b, s + w_off)) if w_off and n_w else []
                events = [struct.unpack_from("<Ii", b, s + ev_off + 8 * k) for k in range(n_ev)] if ev_off else []
                links = [struct.unpack_from("<IfII", b, s + link_off + 16 * k) for k in range(n_link)] if link_off else []
                emit_end, end_time = struct.unpack_from("<If", b, s + 72)
                trans = {}
                for ev, idx in events:
                    if 0 <= idx < len(links):
                        trans[ev] = {"to": links[idx][0], "blend": links[idx][1], "type": links[idx][2], "beat": links[idx][3]}
                states.append({"name": name, "type": typ, "loop": bool(loop), "additive": bool(additive), "animations": anims,
                               "weights": weights, "transitions": trans, "emit_end": emit_end, "end_blend": end_time})
            layers.append({"default": default, "states": states})
    return {"events": event_names, "layers": layers}


def read_material(b):
    """material main data: 136-byte header (base material, texture / setting counts), texture usage thin hashes ->
    texture hashes, setting definitions (type, count, usage, offset, stride) and their floats."""
    base, = struct.unpack_from("<Q", b, 24)
    n_tex, = struct.unpack_from("<I", b, 64)
    n_set, = struct.unpack_from("<I", b, 104)
    p = 136
    keys = struct.unpack_from(f"<{n_tex}I", b, p)
    vals = struct.unpack_from(f"<{n_tex}Q", b, p + 4 * n_tex)
    p += 12 * n_tex
    defs = [struct.unpack_from("<IIIII", b, p + 20 * k) for k in range(n_set)]
    p += 20 * n_set
    settings = {}
    for typ, count, usage, off, stride in defs:
        n = {0: 1, 1: 2, 2: 3, 3: 4}.get(typ, count * stride // 4)
        try:
            settings[usage] = list(struct.unpack_from(f"<{n}f", b, p + off))
        except struct.error:
            settings[usage] = []
    return {"base": base, "textures": dict(zip(keys, vals)), "settings": settings}


def read_texture(dd, name):
    """A Stingray texture -> DDS bytes: main data after its 0xC0 header, then the stream and GPU parts."""
    parts = [dd.read(name, "texture", p) for p in (ar.MAIN, ar.STREAM, ar.GPU)]
    return parts[0][0xC0:] + b"".join(p for p in parts[1:] if p)


def dump(path):
    dd = ar.DataDir()
    names = ar.known_names()
    thin = {h >> 32: n for h, n in names.items()}
    u = read_unit(dd.read(path, "unit"))
    print(f"{path}: bones {u['bones']:016x} ({names.get(u['bones'], '?')}), geometry_group {u['geometry_group']:016x}, "
          f"state_machine {u['state_machine']:016x} ({names.get(u['state_machine'], '?')})")
    bh = None
    try:
        bh, bn = read_bones(dd.read(u["bones"], "bones"))
        thin.update(zip(bh, bn))
    except Exception as e:
        print("bones:", e)
    print(f"{len(u['joints'])} joints")
    for j in u["joints"][:200]:
        t = j.matrix[:3, 3]
        print(f"  {j.index:3d} <- {j.parent:3d} {thin.get(j.name_hash, f'{j.name_hash:08x}'):40s} t=({t[0]:.3f},{t[1]:.3f},{t[2]:.3f})")
    print(f"{len(u['meshes'])} unit meshes, {len(u['layouts'])} layouts, {len(u['skeleton_maps'])} skeleton maps; materials:")
    for k, v in u["materials"].items():
        print(f"  {thin.get(k, f'{k:08x}')} -> {names.get(v, f'{v:016x}')}")
    if u["geometry_group"]:
        infos, layouts = read_geometry_group(dd.read(u["geometry_group"], "geometry_group"))
        heads = infos.get(ar.murmur64a(path) if isinstance(path, str) else path, [])
        print(f"geometry group: {len(heads)} meshes for this unit, {len(layouts)} layouts")
        for m in heads:
            print(f"  {thin.get(m.name_hash, f'{m.name_hash:08x}'):40s} layout {m.layout} groups "
                  f"{[(g[0], g[2], g[4]) for g in m.groups]} materials {[thin.get(x, f'{x:08x}') for x in m.materials]}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    d = sub.add_parser("dump")
    d.add_argument("unit")
    a = ap.parse_args()
    dump(a.unit)
