"""Draws guns in the hands of a native body and beside a native crossbow (both only read from the user's own game files, for looking at).

    hand.py <gun key ...> [--out <folder>]     -> previews/hand_<key>.png (side, front, three quarter; standing aim)
    hand.py --bow <gun key>                    -> previews/crossbow_<key>.png
Needs <out>/compare: bd_m_1427.json (NrTool flver-mesh-dump), wp_a_1506.partsbnd.dcx + tex_1506 (NrTool extract, tpf-dump)."""
import io
import json
from pathlib import Path
import struct
import sys

import numpy as np
from PIL import Image

import guntex
from build_guns import ONE_HANDED, folder, load_sheets
from meshkit import finish, Mesh
from preview import render, sheet_of

ROOT = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(ROOT / "tools/nightwatch/motions"), str(ROOT / "tools/ror2"), str(ROOT / "tools/eldenring")]


def groups_of(d):
    z = np.load(d / "mesh.npz"); g = {}
    for k in z.files:
        m, f = k.split("."); g.setdefault(m, {})[f] = z[k]
    return g


def soup(p, tri, mat, uv=None):
    m = Mesh(); m.tris(p[tri], (uv if uv is not None else p[:, :2] * 4)[tri], mat, 0); m.parts = 1; return finish(m, 70)


def body(cmp, P, Q, names):
    d = json.loads((cmp / "bd_m_1427.json").read_text()); p = np.array(d["positions"]); B = np.array(d["bind"]).reshape(-1, 4, 4); ix = {n: i for i, n in enumerate(names)}
    import rig
    M = []
    for n, b in zip(d["nodes"], B):                                   # bones the rig does not know follow the nearest one it does
        i = ix.get(n) if n in ix and np.linalg.norm(rig.RESTP[ix[n]] - b[3, :3]) < 0.05 else int(np.argmin(np.linalg.norm(rig.RESTP - b[3, :3], axis=1) + 9 * np.array([x.startswith(("Xtra", "Root", "Mast")) for x in names])))
        R = Q[i] @ rig.RESTR[i].T; M.append((R, P[i] - R @ rig.RESTP[i]))
    R, t = np.array([m[0] for m in M]), np.array([m[1] for m in M]); bi, w = np.array(d["bones"]), np.array(d["weights"])
    q = np.einsum("vk,vkij,vj->vi", w, R[bi], p) + np.einsum("vk,vki->vi", w, t[bi]); f = np.array(d["faces"])
    keep = q[f].min(1)[:, 1] > 0.80; f = f[keep]; q = q * [-1, 1, -1]                      # world -> author axes
    n = np.cross(q[f][:, 1] - q[f][:, 0], q[f][:, 2] - q[f][:, 0]); c = q[f].mean(1); axis = np.c_[np.full(len(c), q[:, 0].mean()), c[:, 1], np.full(len(c), q[:, 2].mean())]
    return q, (f if (n * (c - axis)).sum() > 0 else f[:, ::-1])


def in_hand(key, out, tex):
    import rig, clips
    lg = (.012, -.012, .022) if key in ONE_HANDED else (0, .01, .20) if key in ("nw_kilnmouth", "ar_kingsfall") else (0, .035, .28)
    v = rig.pose(clips.AIM, lg=lg, **({"gp": (-.05, .03, .43), "rot": (-8, 4, 0), "chest": (-2, 2, 0)} if key in ONE_HANDED else {}))
    P, Q, info = rig.solve(v); grip, G = info["gun"]; print(key, "arms short (cm):", {k: round(100 * info[k], 1) for k in ("hand_L", "hand_R")})
    q, f = body(out / "compare", P, Q, rig.NAMES); g = soup(q, f, "cloth")
    A = np.array([[-1, 0, 0], [0, 1, 0], [0, 0, -1.0]]); W = np.diag([-1.0, 1, -1]) @ G @ A; o = grip * [-1, 1, -1]      # author gun -> world -> author axes
    for m, d in groups_of(out / key).items():
        g[m] = {**d, "positions": d["positions"] @ W.T + o, "normals": d["normals"] @ W.T, "tangents": np.c_[d["tangents"][:, :3] @ W.T, d["tangents"][:, 3]]}
    views = [dict(yaw=90, pitch=0), dict(yaw=0, pitch=0), dict(yaw=40, pitch=14), dict(yaw=-125, pitch=16)]
    sheet_of([render(g, tex, (900, 640), **k) for k in views]).save(out / "previews" / f"hand_{key}.png")


def crossbow(cmp, number=1506):
    """the one mesh of a native crossbow with its own textures -> groups in author axes"""
    from soulstruct.containers import Binder
    b = next(bytes(e.get_uncompressed_data()) for e in Binder.from_path(cmp / f"wp_a_{number}.partsbnd.dcx").entries if e.entry_id == 200); u = lambda o, n=1: struct.unpack_from(f"<{n}i", b, o)
    data, = u(0x0C); nd, nm, nb, nme, nvb = u(0x14, 5); nfs, = u(0x50); o = 0x80 + nd * 0x40 + nm * 0x20 + nb * 0x80 + nme * 0x30 + nfs * 0x20
    dump = json.loads((cmp / f"{number}.json").read_text()); p, f = np.array(dump["positions"]), np.array(dump["faces"]); uv = None
    for i in range(nvb):
        _, layout, size, count, _, _, _, off = u(o + i * 0x20, 8)
        if layout == 4 and count == len(p): uv = np.frombuffer(b, "<i2", count * 4, data + off).reshape(-1, 4)[:, :2] / 2048.0
    q = np.stack([p[:, 0], p[:, 2], -p[:, 1]], -1); v = np.einsum("ij,ij->i", q[f][:, 0], np.cross(q[f][:, 1], q[f][:, 2])).sum()
    im = {}
    for r in "anm":
        raw = bytearray((cmp / f"tex_{number}" / f"WP_A_{number}_{r}.dds").read_bytes()); raw[128] = {72: 71}.get(raw[128], raw[128]) if raw[84:88] == b"DX10" else raw[128]; im[r] = Image.open(io.BytesIO(bytes(raw)))
    n = np.asarray(im["n"].convert("RGB"), float) / 127.5 - 1; n[..., 2] = np.sqrt(np.clip(1 - n[..., 0] ** 2 - n[..., 1] ** 2, 0, 1))
    return soup(q, f if v > 0 else f[:, ::-1], "bow", uv), {"a": im["a"].convert("RGB"), "n": Image.fromarray(((n + 1) * 127.5).astype(np.uint8)), "m": im["m"].convert("L"), "e": None}


def main():
    argv = sys.argv[1:]; out = folder(argv); tex = load_sheets(out / "textures"); tex["cloth"] = guntex.flat(64, (44, 40, 40), (58, 53, 51), 0.0); keys = [a for a in argv if (out / a / "mesh.npz").exists()]
    if "--bow" in argv:
        g, t = crossbow(out / "compare"); tex["bow"] = t
        for k in keys:
            h = dict(g)
            for m, d in groups_of(out / k).items(): h[m] = {**d, "positions": d["positions"] + [0, -0.33, 0]}
            sheet_of([render(h, tex, (1100, 760), **v) for v in (dict(yaw=90, pitch=10), dict(yaw=52, pitch=24))], 1).save(out / "previews" / f"crossbow_{k}.png")
        return
    for k in keys: in_hand(k, out, tex)


if __name__ == "__main__":
    main()
