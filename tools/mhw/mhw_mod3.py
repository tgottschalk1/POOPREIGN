"""MONSTER HUNTER: WORLD .mod3 (model) reader: skeleton, bind matrices, bone-function map, meshes. Own
implementation; the layout was learned from Mod3-MHW-Importer (AsteriskAmpersand, read as documentation only).

Header: "MOD\\0", u8 version, u8 version2, u16 bones, u16 meshes, u16 materials, i32 vertices, i32 face indices,
  i32, i32 vertex buffer size, i32, u64 groups, u64 date, then u64 offsets: bones, groups, material names, meshes,
  vertex buffer, face buffer, trailing.
Bones (24 bytes): i16 bone function (the id LMT tracks use), u8 parent (255 none), u8 child, f32, f32 length,
  f32 x y z. Then per bone a 4x4 local matrix, then a 4x4 matrix per bone (inverse bind), then a 512-byte
  function -> bone index remap.
Mesh header (80 bytes), then bounding boxes. Vertex address: vertex buffer + mesh vertex offset + block size *
  (vertex sub + vertex base + face index). Vertex block: f32 position, i8x4 normal, i8x4 tangent, f16x2 uv per
  layer, [u32 three 10-bit weights (4th implicit) + u8x4 extra weights (8wt) , u8 bone ids], [u8x4 colour].
"""
from dataclasses import dataclass
import struct

import numpy as np

BLOCKS = {
    0xa756f2f9: (1, 0, False), 0xa5104ca0: (2, 0, False), 0xc3ac03a1: (3, 0, True), 0xc9690ab8: (4, 0, True),
    0x818904dc: (1, 0, True), 0x0f06033f: (2, 0, True), 0xf637401c: (1, 4, False), 0xf471fe45: (2, 4, False),
    0x3c730760: (1, 4, True), 0xb2fc0083: (2, 4, True), 0x81f58067: (1, 8, False), 0x83b33e3e: (2, 8, False),
    0x366995a7: (1, 8, True), 0xb8e69244: (2, 8, True),
}  # blocktype -> (uv layers, weights per vertex, colour)


@dataclass
class Bone:
    index: int
    function: int
    parent: int
    length: float
    position: tuple
    local: np.ndarray      # 4x4 as stored
    inverse_bind: np.ndarray


@dataclass
class Mesh:
    index: int
    material: int
    lod: int
    visible: int
    blocktype: int
    positions: np.ndarray
    normals: np.ndarray
    tangents: np.ndarray
    uvs: list
    bone_ids: np.ndarray
    weights: np.ndarray
    triangles: np.ndarray


def _vertex(data, at, uv_layers, nweights, colour):
    pos = struct.unpack_from("<3f", data, at); at += 12
    nrm = struct.unpack_from("<4b", data, at); at += 4
    tan = struct.unpack_from("<4b", data, at); at += 4
    uvs = []
    for _ in range(uv_layers):
        uvs.append(struct.unpack_from("<2e", data, at)); at += 4
    ids, wts = (), ()
    if nweights:
        packed = struct.unpack_from("<I", data, at)[0]; at += 4
        w = [(packed >> (10 * i)) & 0x3FF for i in range(3)]
        if nweights == 4:
            wts = [x / 1023 for x in w]
            wts.append(max(0.0, 1.0 - sum(wts)))
        else:
            extra = struct.unpack_from("<4B", data, at); at += 4
            wts = [x / 1023 for x in w] + [x / 255 for x in extra]
            wts.append(max(0.0, 1.0 - sum(wts)))
        ids = struct.unpack_from(f"<{nweights}B", data, at); at += nweights
    if colour:
        at += 4
    return pos, nrm, tan, uvs, ids, wts[:nweights]


def read(path, lods=(1, 0xFFFF)):
    data = open(path, "rb").read()
    if data[:4] != b"MOD\0":
        raise ValueError(f"{path}: not a mod3")
    nbones, nmeshes, nmats = struct.unpack_from("<HHH", data, 6)
    offs = struct.unpack_from("<8Q", data, 0x30)
    bone_off, group_off, mat_off, mesh_off, vert_off, face_off = offs[:6]
    bones = []
    for i in range(nbones):
        fn, parent, _child, _u, length, x, y, z = struct.unpack_from("<hBBfffff", data, bone_off + 24 * i)
        bones.append([i, fn, -1 if parent == 255 else parent, length, (x, y, z)])
    mats_at = bone_off + 24 * nbones
    locs = [np.array(struct.unpack_from("<16f", data, mats_at + 64 * i)).reshape(4, 4) for i in range(nbones)]
    invs = [np.array(struct.unpack_from("<16f", data, mats_at + 64 * (nbones + i))).reshape(4, 4) for i in range(nbones)]
    remap = list(data[mats_at + 128 * nbones: mats_at + 128 * nbones + 512]) if nbones else []
    skeleton = [Bone(i, fn, p, ln, pos, locs[i], invs[i]) for i, fn, p, ln, pos in bones]
    materials = [data[mat_off + 128 * i: mat_off + 128 * (i + 1)].split(b"\0")[0].decode() for i in range(nmats)]
    meshes = []
    for m in range(nmeshes):
        h = mesh_off + 80 * m
        _shadow, vcount, visible, mat, lod, _wd, block, _u3 = struct.unpack_from("<HHHHiHBB", data, h)
        vsub, voff, btype, foff, fcount, vbase = struct.unpack_from("<6I", data, h + 16)
        if lods and lod not in lods:
            continue
        if btype not in BLOCKS:
            raise ValueError(f"mesh {m}: unknown vertex block {btype:#x}")
        uv_layers, nweights, colour = BLOCKS[btype]
        idx = np.frombuffer(data, "<u2", fcount, face_off + 2 * foff).astype(np.int64)
        # Indices address the kind block from the mesh's vertex base; vertexSub is their running start.
        lo = int(idx.min())
        used = np.unique(idx)
        local = {int(v): n for n, v in enumerate(used)}
        verts = [_vertex(data, vert_off + voff + block * (vbase + int(v)), uv_layers, nweights, colour) for v in used]
        tri = np.array([local[int(v)] for v in idx]).reshape(-1, 3)
        pos = np.array([v[0] for v in verts], np.float32)
        nrm = np.array([v[1][:3] for v in verts], np.float32) / 127.0
        tan = np.array([v[2] for v in verts], np.float32) / 127.0
        uvs = [np.array([v[3][k] for v in verts], np.float32) for k in range(uv_layers)]
        ids = np.array([v[4] for v in verts], np.int32) if nweights else np.zeros((len(verts), 0), np.int32)
        wts = np.array([v[5] for v in verts], np.float32) if nweights else np.zeros((len(verts), 0), np.float32)
        meshes.append(Mesh(m, mat, lod, visible, btype, pos, nrm, tan, uvs, ids, wts, tri))
        del lo
    return skeleton, remap, materials, meshes


if __name__ == "__main__":
    import sys
    for p in sys.argv[1:]:
        skel, remap, mats, meshes = read(p)
        print(f"{p}: {len(skel)} bones, functions {sorted(b.function for b in skel)[:12]}..., {len(mats)} materials, "
              f"{len(meshes)} LOD0 meshes, {sum(len(m.positions) for m in meshes)} vertices, "
              f"{sum(len(m.triangles) for m in meshes)} triangles")
