"""Models for the in-game codex: extracted/codex/models/<registry id, dots as underscores>.pmdl (needs tools/codex/ModelDump
built: `dotnet build -c Release -o bin/out` in that folder).

    PYTHONUTF8=1 tools/.venv/Scripts/python.exe tools/codex/models.py [--only id,prefix*,...] [--list] [--force] [--jobs 14]

Resumable: finished files are skipped. Reads (never writes) the staged mod, Daybreak and the installed game.
.pmdl, little endian: "PMDL", u32 version 1, vertices, indices, texture w, h; f32 min[3], max[3]; vertices * f32 pos[3], normal[3],
uv[2]; indices * u16; w*h*4 bytes RGBA (sRGB, straight alpha). Metres, +Y up, front towards +Z, right-handed (seen from
+Z the model's own right hand is on the left), lowest point y = 0, triangles counter-clockwise from outside.
"""
import argparse
import base64
import collections
import fnmatch
import json
import multiprocessing as mp
import os
from pathlib import Path
import re
import shutil
import struct
import subprocess
import sys
import time

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
TEST = Path("C:/GameMashups/PoopreignTest")
ADDON = Path("C:/GameMashups/PoopreignDaybreak")
DAYBREAK = Path("C:/GameMashups/Daybreak/Daybreak 2.1.9 Hotfix-1/mod")
TOOL = ROOT / "tools/codex/ModelDump/bin/out/ModelDump.exe"
SMITHBOX = ROOT / "tools/smithbox"   # working directory of the tool (oodle)
OUT = ROOT / "extracted/codex/models"
WORK = ROOT / "extracted/codex/work"
ORDER = "ror2 hd2 minecraft valheim mhw lotf ds1 ds2 ds3 sekiro bloodborne er tung granny encounter vanilla daybreak nr".split()
LOW = 0x4000 if os.name == "nt" else 0   # BELOW_NORMAL_PRIORITY_CLASS
# materials that only draw effects, shadows or helper planes
SKIP_MATERIAL = re.compile(r"shadow|dmy|dummy|dissolve|decal|blood|invisible|nodraw|occlu|distort|_haze|hide|_arts_|_snow$|clone_", re.I)


def load_json(path):
    t = Path(path).read_text(encoding="utf8")
    try:
        return json.loads(t)
    except json.JSONDecodeError:   # hand written files carry comments
        t = re.sub(r'(?m)^\s*//.*$|(?<=[,{\[\d"\]}])\s*//.*$', "", t)
        return json.loads(re.sub(r",(\s*[}\]])", r"\1", t))


def entries():
    out = []
    for e in load_json(TEST / "data/enemies.json")["entries"]:
        if not e.get("spawnable"):
            continue
        d = e.get("definition")
        spawn = (load_json(TEST / d) if d else e).get("spawn")
        if not spawn:
            continue
        idle = []
        clips = (TEST / d).parent / "animations.json" if d else None
        if clips and clips.exists():
            a = load_json(clips)["animations"]
            idle = [x["id"] for x in a if x.get("request") == 20002]
            idle += [x["id"] for x in a if re.search(r"idle", x.get("name", ""), re.I) and x["id"] not in idle][:3]
        g = e["id"].split(".")[0]
        out.append(dict(id=e["id"], game=g, name=e["display_name"], model=spawn["model"], npc=spawn["npc_param"],
                        init=spawn.get("chara_init_param", -1), kind=e.get("kind") or "enemy", idle=idle,
                        roots=[str(DAYBREAK if g == "daybreak" else TEST / "mod")]))
    codex = ROOT / "data/codex/entries.json"
    known = {e["id"] for e in out}
    for e in load_json(codex)["enemies"] if codex.exists() else []:   # the original game's own enemies, not in the registry as spawnable
        if e["id"] not in known and re.fullmatch(r"nr\.c\d{4}", e["id"]):
            m = {"c4310": "c4311", "c4350": "c4351"}.get(e["id"][3:], e["id"][3:])   # the base numbers hold only a placeholder
            out.append(dict(id=e["id"], game="nr", name=e["name"], model=m, npc=f"base:{m}", init=-1, kind=e.get("kind") or "boss", idle=[], roots=[]))
    return sorted(out, key=lambda e: ORDER.index(e["game"]) if e["game"] in ORDER else 99)


def masks(rows):
    """{npc row: [32 display mask bits] or None}, cached."""
    f = WORK / "npc_masks.json"
    have = json.loads(f.read_text()) if f.exists() else {}
    want = [r for r in rows if str(r) not in have]
    if want:
        base = [r for r in want if str(r).startswith("base:")]
        want = [r for r in want if r not in base]
        sys.path[:0] = [str(ROOT / "tools/daybreak"), str(ROOT / "tools/eldenring")]
        from chr_common import Reg
        if base:
            from chr_common import GAME
            reg = Reg(GAME)
            ids = sorted(reg.table("NpcParam").rows)
            for r in base:   # a character's usual look: the mask pattern most of its rows share
                n = int(r[6:]) * 10000
                looks = [tuple(int(reg.row("NpcParam", i).get(f"modelDispMask{k}", 0)) for k in range(32)) for i in ids if n <= i < n + 10000]
                have[r] = list(collections.Counter(looks).most_common(1)[0][0]) if looks else None
        for folder in (TEST / "mod", ADDON / "mod", DAYBREAK) if want else ():
            reg = Reg(folder)
            table = reg.table("NpcParam")
            for r in [r for r in want if str(r) not in have]:
                if r in table.rows:
                    v = reg.row("NpcParam", r)
                    have[str(r)] = [int(v.get(f"modelDispMask{i}", 0)) for i in range(32)]
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(json.dumps(have))
    return have


# ---------------------------------------------------------------- reading one dumped model

def rot(q):
    x, y, z, w = np.asarray(q, float) / (np.linalg.norm(q) or 1)
    return np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
                     [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
                     [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]])


def posed(info):
    """Skinning matrix (column vectors) of every model node at the idle clip's first frame."""
    nodes = info["nodes"]
    bind = [np.array(n["bind"], float).reshape(4, 4).T for n in nodes]
    if not info["skeleton"]:
        return np.array([np.eye(4)] * len(nodes)), "bind pose"
    bones = info["skeleton"]["bones"]
    local = [(np.array(b["t"], float), rot(b["r"]), np.array(b["s"], float)) for b in bones]
    clip, note = info["clip"], "reference pose"
    if clip:
        sys.path.insert(0, str(ROOT / "tools/convert"))
        import soulstruct_fixes  # noqa: F401
        from soulstruct.havok.spline_compression import SplineCompressedAnimationData
        data = SplineCompressedAnimationData(list(base64.b64decode(clip["data"])), clip["tracks"], 1)
        for track, bone in enumerate(clip["map"] or range(clip["tracks"])):
            if 0 <= bone < len(bones) and track < clip["tracks"]:
                q = data.blocks[0][track].get_trs_transform_at_frame(0.0)
                t = np.array([float(x) for x in q.translation.data][:3])
                # weapons the clip parks far below the ground (the game swaps them in later) go back into the hand
                ref = np.linalg.norm(bones[bone]["t"])
                if re.search(r"weapon|shield|sword|bow|knife|spear", bones[bone]["name"], re.I) and ref < .5 and np.linalg.norm(t) > max(1, 4 * ref):
                    continue
                local[bone] = (t, rot([float(x) for x in q.rotation.data]), np.array([float(x) for x in q.scale.data][:3]))
        note = f"clip {clip['id']} of {clip['from']}"
    qs, world = [], []   # Havok's transform product: scales multiply, a parent's scale does not move its children
    for i, b in enumerate(bones):
        t, r, sc = local[i]
        if b["parent"] >= 0:
            pt, pr, ps = qs[b["parent"]]
            t, r, sc = pt + pr @ t, pr @ r, ps * sc
        qs.append((t, r, sc))
        m = np.eye(4); m[:3, :3] = r * sc; m[:3, 3] = t
        world.append(m)
    by_name = {}
    for i, b in enumerate(bones):
        by_name.setdefault(b["name"], world[i])
    now, inv = [None] * len(nodes), [np.linalg.pinv(b) for b in bind]

    def node(i):
        if now[i] is None:
            p = nodes[i]["parent"]
            if nodes[i]["name"] in by_name:
                now[i] = by_name[nodes[i]["name"]]
            elif p >= 0:   # a node the skeleton does not know hangs on its parent
                now[i] = node(p) @ inv[p] @ bind[i]
            else:
                now[i] = bind[i]
        return now[i]
    return np.array([node(i) @ inv[i] for i in range(len(nodes))]), note


def geometry(folder, info):
    raw, at, out = (folder / "geo.bin").read_bytes(), 0, []
    for m in info["meshes"]:
        n, t = m["verts"], m["tris"]
        v = np.frombuffer(raw, "<f4", n * 23, at).reshape(n, 23); at += n * 92
        f = np.frombuffer(raw, "<i4", t * 3, at).reshape(t, 3); at += t * 12
        out.append((v, f))
    return out


_tex = {}


def texture(path):
    """RGBA uint8 of a .tex written by ModelDump."""
    import texture2ddecoder as dec
    raw = Path(path).read_bytes()
    end = raw.index(b"\n")
    fmt, w, h = raw[:end].decode().split()
    w, h, d = int(w), int(h), raw[end + 1:]
    kind = {"DXT1": "bc1", "DXGI71": "bc1", "DXGI72": "bc1", "DXGI70": "bc1", "DXT5": "bc3", "DXGI77": "bc3", "DXGI78": "bc3", "DXGI76": "bc3",
            "DXGI98": "bc7", "DXGI99": "bc7", "DXGI97": "bc7", "ATI1": "bc4", "BC4U": "bc4", "DXGI80": "bc4", "ATI2": "bc5", "DXGI83": "bc5",
            "DXGI95": "bc6", "DXGI96": "bc6"}.get(fmt)
    if kind:
        pw, ph = (w + 3) // 4 * 4, (h + 3) // 4 * 4
        a = np.frombuffer(getattr(dec, "decode_" + kind)(d, pw, ph), np.uint8).reshape(ph, pw, 4)[:h, :w, [2, 1, 0, 3]].copy()
        if kind == "bc1":   # punch-through texels
            b = np.frombuffer(d, "<u2")[: pw * ph // 4].reshape(ph // 4, pw // 4, 4)
            bits = b[..., 2].astype(np.uint32) | b[..., 3].astype(np.uint32) << 16
            punch = np.zeros((ph, pw), bool)
            for k in range(16):
                punch[k // 4::4, k % 4::4] = (b[..., 0] <= b[..., 1]) & (bits >> (2 * k) & 3 == 3)
            a[..., 3] = np.where(punch[:h, :w], 0, 255)
        return a
    if fmt in ("DXT3", "DXGI74", "DXGI75"):   # bc2: colour as bc1 blocks, 4 bit alpha
        b = np.frombuffer(d, np.uint8).reshape(-1, 16)
        pw, ph = (w + 3) // 4 * 4, (h + 3) // 4 * 4
        a = np.frombuffer(dec.decode_bc1(b[:, 8:].tobytes(), pw, ph), np.uint8).reshape(ph, pw, 4)[:, :, [2, 1, 0, 3]].copy()
        al = np.stack([b[:, :8] & 15, b[:, :8] >> 4], 2).reshape(ph // 4, pw // 4, 4, 4) * 17
        a[..., 3] = al.transpose(0, 2, 1, 3).reshape(ph, pw)
        return a[:h, :w]
    n = len(d) // (w * h)
    a = np.frombuffer(d, np.uint8)[: w * h * n].reshape(h, w, n)
    if n == 4:
        swap = fmt.endswith("FF0000") or fmt in ("DXGI87", "DXGI91")
        return a[..., [2, 1, 0, 3]].copy() if swap else a.copy()
    if n == 3:
        return np.dstack([a[..., [2, 1, 0]], np.full((h, w), 255, np.uint8)])
    return np.dstack([a[..., 0]] * 3 + [np.full((h, w), 255, np.uint8)])


# ---------------------------------------------------------------- atlas

def components(faces, n):
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import connected_components
    e = np.r_[faces[:, [0, 1]], faces[:, [1, 2]]]
    _, label = connected_components(coo_matrix((np.ones(len(e)), (e[:, 0], e[:, 1])), shape=(n, n)), directed=False)
    return label


def pack(sizes, w, h):
    """Shelf packing; positions or None."""
    order, x, y, shelf, pos = sorted(range(len(sizes)), key=lambda i: -sizes[i][1]), 0, 0, 0, [None] * len(sizes)
    for i in order:
        a, b = sizes[i]
        if a > w:
            return None
        if x + a > w:
            x, y, shelf = 0, y + shelf, 0
        if y + b > h:
            return None
        pos[i] = (x, y); x += a; shelf = max(shelf, b)
    return pos


def resample(img, u0, v0, u1, v1, w, h, nearest):
    """The tiling texture's window [u0,u1]x[v0,v1] as w x h pixels."""
    from PIL import Image
    H, W = img.shape[:2]
    over = 1 if nearest else max(1, min(8, int(np.ceil(max((u1 - u0) * W / w, (v1 - v0) * H / h)))))
    xs = np.floor((u0 + (np.arange(w * over) + .5) / (w * over) * (u1 - u0)) * W).astype(int) % W
    ys = np.floor((v0 + (np.arange(h * over) + .5) / (h * over) * (v1 - v0)) * H).astype(int) % H
    a = img[np.ix_(ys, xs)].astype(np.float32)
    if over == 1:
        return a.astype(np.uint8)
    mean = lambda x: x.reshape(h, over, w, over, -1).mean((1, 3))
    al = mean(a[..., 3:])
    colour = np.where(al > 2, mean(a[..., :3] * a[..., 3:]) / np.maximum(al, 1e-3), mean(a[..., :3]))
    return np.clip(np.dstack([colour, al]) + .5, 0, 255).astype(np.uint8)


def pick(mat, word):
    s = [x for x in mat["slots"] if x["tex"] >= 0 and re.search(word, x["type"], re.I)]
    return s[0] if s else None


def tidy(pos, rest, faces, game):
    """Without triangles the pose tears and parts parked far from the body."""
    if game in ("minecraft", "ror2", "valheim"):
        return faces
    edge = lambda p: np.max([np.linalg.norm(p[faces[:, k]] - p[faces[:, (k + 1) % 3]], axis=1) for k in range(3)], 0)
    v = pos[np.unique(faces)]
    height = np.ptp(np.percentile(v, [3, 97], axis=0), axis=0).max()
    e = edge(pos)
    keep = (e < .08 * height) | (e < 4 * edge(rest) + .01 * height)
    if keep.mean() > .8:
        faces = faces[keep]
    weld = np.unique(np.round(rest / max(np.ptp(rest, axis=0).max(), 1e-3) * 5000).astype(int), axis=0, return_inverse=True)[1].ravel()
    label = components(weld[faces], weld.max() + 1)[weld[faces[:, 0]]]
    ids, label = np.unique(label, return_inverse=True)
    n = np.bincount(label)
    lo, hi = np.full((len(ids), 3), np.inf), np.full((len(ids), 3), -np.inf)
    for k in range(3):
        np.minimum.at(lo, label, pos[faces[:, k]]); np.maximum.at(hi, label, pos[faces[:, k]])
    main = int(np.argmax(n)); inside = np.zeros(len(ids), bool); inside[main] = True
    a, b = lo[main].copy(), hi[main].copy()
    while True:   # grow the body box over everything close to it
        gap = np.linalg.norm(np.maximum(0, np.maximum(lo - b, a - hi)), axis=1)
        new = ~inside & (gap < .16 * height)
        if not new.any():
            break
        inside |= new; a, b = np.minimum(a, lo[new].min(0)), np.maximum(b, hi[new].max(0))
    return faces[inside[label]] if n[inside].sum() > .5 * n.sum() else faces


def build(folder, info, entry, mask, dest):
    skin, note = posed(info)
    pos, nrm, uvs, mat_id, faces, base, rest = [], [], [], [], [], 0, []
    for m, (v, f) in zip(info["meshes"], geometry(folder, info)):
        mat = info["mats"][m["mat"]]
        num = re.match(r"\s*#(\d+)#", mat["name"])
        if num and mask and int(num[1]) < 32 and not mask[int(num[1])]:
            continue
        if SKIP_MATERIAL.search(mat["mtd"]) or SKIP_MATERIAL.search(mat["shader"]) or re.search(r"shadow|dummy", mat["name"], re.I):
            continue
        idx, w = v[:, 6:10].astype(int), v[:, 10:14]
        hom, p, q = np.c_[v[:, :3], np.ones(len(v))], np.zeros((len(v), 3)), np.zeros((len(v), 3))
        for k in range(4):
            if w[:, k].any():
                s = skin[idx[:, k]]
                p += w[:, k, None] * np.einsum("nij,nj->ni", s, hom)[:, :3]
                q += w[:, k, None] * np.einsum("nij,nj->ni", s[:, :3, :3], v[:, 3:6])
        pos.append(p); rest.append(v[:, :3]); nrm.append(q); uvs.append(v[:, 14:16]); mat_id.append(np.full(len(v), m["mat"])); faces.append(f + base); base += len(v)
    if not pos:
        raise ValueError("no visible mesh")
    pos, nrm, uv, mat_id, faces = np.concatenate(pos), np.concatenate(nrm), np.concatenate(uvs).astype(float), np.concatenate(mat_id), np.concatenate(faces)
    pos[:, 2] *= -1; nrm[:, 2] *= -1   # the engine is left-handed and its models look along -Z
    ok = np.isfinite(pos[faces]).all((1, 2)) & np.isfinite(uv[faces]).all((1, 2))
    faces = tidy(pos, np.concatenate(rest), faces[ok], entry["game"])
    big = entry["kind"] in ("boss", "miniboss", "main_boss", "field_boss")
    source_tris, limit = len(faces), 6000 if big or entry["game"] == "hd2" else 4000

    if len(faces) > limit:
        a, b = folder / "s_in.bin", folder / "s_out.bin"
        rec = np.zeros(len(pos), np.dtype([("p", "<f4", 3), ("u", "<f4", 2), ("m", "<i4")]))
        rec["p"], rec["u"], rec["m"] = np.nan_to_num(pos), np.nan_to_num(uv), mat_id
        a.write_bytes(struct.pack("<ii", len(pos), len(faces)) + rec.tobytes() + faces.astype("<i4").tobytes())
        subprocess.run([str(TOOL), "simplify", str(a), str(b), str(limit)], check=True, creationflags=LOW, cwd=SMITHBOX, capture_output=True)
        faces = np.frombuffer(b.read_bytes(), "<i4", offset=4).reshape(-1, 3)
    used, inv = np.unique(faces, return_inverse=True)
    faces = inv.reshape(-1, 3)
    pos, nrm, uv, mat_id = pos[used], nrm[used], uv[used], mat_id[used]

    # shift every uv island into the first tile, then bake one window per texture
    label = components(faces, len(pos))
    low = np.full((label.max() + 1, 2), np.inf)
    np.minimum.at(low, label, uv)
    uv -= np.floor(low + 1e-3)[label]
    face_mat = mat_id[faces[:, 0]]
    area = np.linalg.norm(np.cross(pos[faces[:, 1]] - pos[faces[:, 0]], pos[faces[:, 2]] - pos[faces[:, 0]]), axis=1) / 2
    groups, missing = collections.defaultdict(list), []
    for m in np.unique(face_mat):
        mat = info["mats"][m]
        al = pick(mat, "albedo|diffuse") or next((x for x in mat["slots"] if x["tex"] >= 0 and re.search(r"_a\.\w+$", x["path"], re.I)), None)
        em = pick(mat, "emissive") if entry["game"] in ("ror2", "hd2", "minecraft", "valheim", "mhw", "lotf", "tung", "granny") else None
        if not al:
            missing.append(f"{mat['name']} / {mat['mtd']}")
        groups[al["tex"] if al else -1, em["tex"] if em else -1].append(m)
    blocky, rects = entry["game"] == "minecraft", []
    # a material without a readable colour texture takes the average colour of the others
    tones = [t[t[..., 3] > 100][:, :3].mean(0) for t in (texture(folder / f"{al}.tex") for al, _ in groups if al >= 0) if (t[..., 3] > 100).any()]
    plain = np.full((4, 4, 4), 255, np.uint8); plain[..., :3] = np.mean(tones, 0) if tones else 130
    for (al, em), ms in groups.items():
        fs = np.isin(face_mat, ms)
        vs = np.unique(faces[fs])
        lo, hi = uv[vs].min(0), uv[vs].max(0)
        hi = np.minimum(np.maximum(hi, lo + 1e-3), lo + 8)
        img = texture(folder / f"{al}.tex") if al >= 0 else plain.copy()
        if em >= 0:
            e = texture(folder / f"{em}.tex")
            H, W = max(img.shape[0], e.shape[0]), max(img.shape[1], e.shape[1])
            if al < 0: img = np.zeros((4, 4, 4), np.uint8); img[..., 3] = 255
            grow = lambda t: t[np.ix_(np.arange(H) * t.shape[0] // H, np.arange(W) * t.shape[1] // W)]
            img, e = grow(img).copy(), grow(e)
            if e[..., :3].mean() < 100:   # a real glow map, not a constant white one
                img[..., :3] = np.minimum(255, img[..., :3].astype(int) + e[..., :3])
        # alpha counts only where it cuts shapes out; elsewhere the channel stores something else
        c = (uv[faces[fs]].mean(1) % 1 * [img.shape[1], img.shape[0]]).astype(int)
        x0, y0, x1, y1 = [int(np.floor(z)) for z in (*(lo * [img.shape[1], img.shape[0]]), *(hi * [img.shape[1], img.shape[0]]))]
        win = img[np.ix_(np.arange(y0, max(y1, y0 + 1)) % img.shape[0], np.arange(x0, max(x1, x0 + 1)) % img.shape[1], [3])].ravel()
        clear, solid = (win < 60).mean(), (win > 190).mean()
        at_faces = img[c[:, 1] % img.shape[0], c[:, 0] % img.shape[1], 3]
        cut = clear > .01 and solid > .08 and clear + solid > .6 and (at_faces > 100).mean() > .08
        if not cut:
            img = img.copy(); img[..., 3] = 255
        rects.append(dict(faces=fs, verts=vs, lo=lo, hi=hi, img=img, area=float(area[fs].sum()) + 1e-6, cut=cut))
    size = 512 if big else 256
    total = sum(r["area"] for r in rects)
    pad = 2

    def sizes(scale):
        out = []
        for r in rects:
            span = (r["hi"] - r["lo"]) * [r["img"].shape[1], r["img"].shape[0]]
            asp = float(np.clip(span[0] / max(span[1], 1e-3), 1 / 6, 6))
            side = scale * size * max(np.sqrt(r["area"] / total), .12)
            w, h = side * np.sqrt(asp), side / np.sqrt(asp)
            cap = min(1, max(span[0] * (8 if blocky else 1), 8) / w, max(span[1] * (8 if blocky else 1), 8) / h)
            out.append((int(max(4, w * cap)) + 2 * pad, int(max(4, h * cap)) + 2 * pad))
        return out
    a, b = .01, 4.0
    for _ in range(18):
        mid = (a + b) / 2
        a, b = (mid, b) if pack(sizes(mid), size, size) else (a, mid)
    sz = sizes(a); at = pack(sz, size, size)
    if at is None:
        raise ValueError(f"atlas does not fit ({len(rects)} textures)")
    if max(p[1] + s[1] for p, s in zip(at, sz)) <= size // 2: tall = size // 2
    else: tall = size
    atlas, new = np.zeros((tall, size, 4), np.uint8), uv.copy()
    for r, (x, y), (w, h) in zip(rects, at, sz):
        iw, ih, span = w - 2 * pad, h - 2 * pad, r["hi"] - r["lo"]
        m = span * [pad / iw, pad / ih]
        atlas[y:y + h, x:x + w] = resample(r["img"], *(r["lo"] - m), *(r["hi"] + m), w, h, blocky)
        new[r["verts"]] = (np.array([x + pad, y + pad]) + (np.clip(uv[r["verts"]], r["lo"], r["hi"]) - r["lo"]) / span * [iw, ih]) / [size, tall]

    nrm /= np.linalg.norm(nrm, axis=1, keepdims=True) + 1e-9
    face_n = np.cross(pos[faces[:, 1]] - pos[faces[:, 0]], pos[faces[:, 2]] - pos[faces[:, 0]])
    flip = (face_n * nrm[faces].sum(1)).sum(1) < 0
    faces[flip] = faces[flip][:, ::-1]
    lo, hi = pos.min(0), pos.max(0)
    pos -= [(lo[0] + hi[0]) / 2, lo[1], (lo[2] + hi[2]) / 2]
    if len(pos) > 20000: raise ValueError(f"{len(pos)} vertices")
    lo, hi = pos.min(0), pos.max(0)
    blob = b"PMDL" + struct.pack("<5I6f", 1, len(pos), faces.size, size, tall, *lo, *hi)
    blob += np.c_[pos, nrm, new].astype("<f4").tobytes() + faces.astype("<u2").tobytes() + atlas.tobytes()
    tmp = dest.with_suffix(f".tmp{os.getpid()}"); tmp.write_bytes(blob); os.replace(tmp, dest)
    return dict(id=entry["id"], ok=True, model=entry["model"], pose=note, tris=len(faces), source_tris=source_tris, verts=len(pos), textures=len(rects),
                cut=int(sum(r["cut"] for r in rects)), missing_textures=missing, size=[round(float(x), 2) for x in hi - lo], bytes=len(blob))


def batch(args):
    """One worker: dump a few models with the C# tool, build every entry that uses them."""
    index, items, mask = args
    work = WORK / f"b{index}"
    shutil.rmtree(work, ignore_errors=True); work.mkdir(parents=True)
    jobs = [dict(out=str(work / str(i)), model=es[0]["model"], roots=es[0]["roots"], idle=es[0]["idle"] or [0]) for i, es in enumerate(items)]
    (work / "jobs.json").write_text(json.dumps(jobs))
    mats = ";".join([str(TEST / "mod/material/allmaterial.matbinbnd.dcx"), str(DAYBREAK / "material/allmaterial.matbinbnd.dcx"),
                     str(DAYBREAK / "material/allmaterial_dlc01.matbinbnd.dcx"), "game"])
    r = subprocess.run([str(TOOL), str(work / "jobs.json"), mats], capture_output=True, text=True, encoding="utf8", errors="replace", cwd=SMITHBOX, creationflags=LOW)
    log = {}
    for line in r.stdout.splitlines():
        if line.startswith("FAIL"): log[line.split()[1]] = line
    notes, out = [x for x in r.stdout.splitlines() if x.startswith("note")], []
    for job, es in zip(jobs, items):
        folder = Path(job["out"])
        for e in es:
            try:
                if not (folder / "info.json").exists(): raise RuntimeError(log.get(job["out"]) or r.stderr[-300:])
                info = json.loads((folder / "info.json").read_text(encoding="utf8"))
                res = build(folder, info, e, mask.get(str(e["npc"])), OUT / f"{e['id'].replace('.', '_')}.pmdl")
                res["notes"] = [n for n in notes if f" {e['model']} " in n]
            except Exception as x:  # noqa: BLE001
                import traceback
                res = dict(id=e["id"], ok=False, model=e["model"], error=f"{type(x).__name__}: {x}", trace=traceback.format_exc()[-500:])
            out.append(res)
    if not os.environ.get("CODEX_KEEP"): shutil.rmtree(work, ignore_errors=True)
    return out


def lower():
    if os.name == "nt":
        import ctypes
        k = ctypes.windll.kernel32
        k.GetCurrentProcess.restype = ctypes.c_void_p
        k.SetPriorityClass(ctypes.c_void_p(k.GetCurrentProcess()), LOW)


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--only"); p.add_argument("--list", action="store_true"); p.add_argument("--force", action="store_true")
    p.add_argument("--jobs", type=int, default=14)
    a = p.parse_args()
    es = entries()
    if a.only:
        pats = a.only.split(",")
        es = [e for e in es if any(fnmatch.fnmatch(e["id"], x) for x in pats)]
    path = lambda e: OUT / f"{e['id'].replace('.', '_')}.pmdl"
    if a.list:
        for e in es: print("done" if path(e).exists() else "open", e["id"], e["model"], e["npc"], e["kind"], e["idle"][:2], e["name"], sep="\t")
        return
    todo = [e for e in es if a.force or not path(e).exists()]
    print(f"{len(es)} entries, {len(todo)} to do", flush=True)
    if not todo: return
    OUT.mkdir(parents=True, exist_ok=True); WORK.mkdir(parents=True, exist_ok=True)
    mask = masks([e["npc"] for e in todo])
    by = collections.OrderedDict()
    for e in todo: by.setdefault((tuple(e["roots"]), e["model"], tuple(e["idle"][:1])), []).append(e)
    items = list(by.values()); n = 4 if len(items) > 40 else 2
    batches = [(f"{os.getpid()}_{i}", items[i:i + n], mask) for i in range(0, len(items), n)]
    rep = WORK.parent / "models_report.json"
    report = json.loads(rep.read_text(encoding="utf8")) if rep.exists() else {}
    start, done = time.time(), 0
    with mp.Pool(min(a.jobs, len(batches)), initializer=lower) as pool:
        for res in pool.imap_unordered(batch, batches):
            for r in res:
                report[r["id"]] = r; done += 1
                if not r["ok"]: print("FAIL", r["id"], r["error"][:300], flush=True)
            rep.write_text(json.dumps(report, indent=1), encoding="utf8")
            print(f"{done}/{len(todo)} {time.time() - start:.0f}s", flush=True)


if __name__ == "__main__":
    main()
