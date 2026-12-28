"""Nightwatch meshes -> Nightreign weapon parts, with the bowguns' converter chain (tools/weapons/mhw_weapon_model.py).

    tools/.venv/Scripts/python.exe tools/nightwatch/models/convert.py [key[=model id] ...] [--no-glow]
    tools/.venv/Scripts/python.exe tools/nightwatch/models/convert.py --check
    ... [--dir <folder>] [--ids <json>]: other models folder and id file (default extracted/nightwatch/models, data/nightwatch_ids.json)

Model ids: data/nightwatch_ids.json; a call-in prop has none, so give it one with key=id (without: files are named by key).
Space: author frame (x right, y up, z muzzle) -> part frame (x, -z, y): muzzle down -Y, top +Z, grip at the origin.
Dummy points: 200 muzzle, 201 feed / drum, 202 sight, 203 support hand, 204 butt (props: 200 light, 201 ground / tip, 202 top);
the native greatsword's points (100, 110, 120, 122, 130, 300, 301, 400, 401, 420) lie along the bore, 100 at the muzzle.
--no-glow: lamp glass on the plain material (no emissive shader variant)."""
import json
from pathlib import Path
import shutil
import struct
import sys

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(ROOT / "tools/weapons"), str(ROOT / "tools/mhw"), str(ROOT / "tools/ror2"), str(ROOT / "tools/eldenring")]
from mhw_weapon_model import run  # noqa: E402
from ror2_extract import write_dds  # noqa: E402
from soulstruct.containers import Binder  # noqa: E402

OPT = {k: Path(sys.argv.pop(sys.argv.index(k) + 1)).resolve() for k in ("--dir", "--ids") if k in sys.argv}
OUT = OPT.get("--dir", ROOT / "extracted/nightwatch/models")
IDS = OPT.get("--ids", ROOT / "data/nightwatch_ids.json")
DONOR = ROOT / "extracted/nightwatch/models/donor"
POINTS = {"muzzle": 200, "feed": 201, "sight": 202, "support": 203, "butt": 204, "light": 200, "ground": 201, "tip": 201, "top": 202}
NATIVE_REACH = 1.124  # wp_a_0600's hit dummy 100 (m)


def to_part(v):
    v = np.asarray(v, float)
    return np.stack([v[..., 0], -v[..., 2], v[..., 1]], -1)


def load(key):
    z = np.load(OUT / key / "mesh.npz")
    groups = {}
    for k in z.files:
        m, f = k.split(".")
        groups.setdefault(m, {})[f] = z[k]
    return groups, json.loads((OUT / key / "points.json").read_text())


def model_json(key, name, work, glow):
    groups, info = load(key)
    textures, mats, meshes = {}, [], []
    (work / "textures").mkdir(parents=True)
    for i, (m, g) in enumerate(sorted(groups.items())):
        names = {}
        for role, kind in (("a", "a"), ("n", "n"), ("m", "m"), ("e", "a")):
            src = OUT / "textures" / f"{m}_{role}.png"
            if not src.exists() or (role == "e" and not glow):
                continue
            t = f"{name}_{m}_{role}"
            im = Image.open(src)
            if im.width > 512 and m not in ("engrave", "scroll", "walnut"):  # tiling sheets: 512 is enough at 0.25 m per repeat
                im = im.resize((512, 512), Image.LANCZOS)
            textures[t] = write_dds(im, work / "textures" / f"{t}.dds", kind)
            names[role] = t
        mats.append({"name": f"{name}_{m}", "albedo": names["a"], "normal": names["n"], "metallic": names["m"], "emissive": names.get("e"),
                     "cull": 2, "alpha_cutoff": None})
        # native weapons (wp_a_0200 / 0600, measured) keep the texture's +V direction in the tangent and (N x T) * w = +U
        tan = np.c_[to_part(np.cross(g["normals"], g["tangents"][:, :3]) * g["tangents"][:, 3:]), -g["tangents"][:, 3:]]
        n = len(g["positions"])
        # the axis swap is a pure rotation (det +1): the bowgun chain expects counter-clockwise = outward, as authored
        meshes.append({"material": i, "renderer": m, "positions": to_part(g["positions"]).round(6).tolist(), "normals": to_part(g["normals"]).round(5).tolist(),
                       "tangents": tan.round(5).tolist(), "uvs": g["uvs"].round(6).tolist(), "bone_indices": [[0, 0, 0, 0]] * n,
                       "bone_weights": [[1.0, 0, 0, 0]] * n, "triangles": g["triangles"].tolist()})
    top = max(max(p[1] for p in m["positions"]) for m in meshes)
    doc = {"dst": name, "nodes": [{"name": name, "parent": -1, "t": [0, 0, 0], "q": [0, 0, 0, 1], "s": [1, 1, 1]}], "meshes": meshes, "materials": mats,
           "textures": textures, "dummies": [], "dummy_names": {}, "model_scale": 1.0, "nr_scale": 1.0, "body_fx": [], "model_prefab": key,
           "height_m": top, "state_masks": []}
    (work / "model.json").write_text(json.dumps(doc))
    return {k: to_part(v) for k, v in info["points"].items()}


def flver_of(path):
    return next(bytes(e.get_uncompressed_data()) for e in Binder.from_path(path).entries if e.entry_id == 200)


def dummies(data):
    """{id: (record offset, position)}; FLVER2: header 0x80, then 0x40 bytes per dummy, position first, id at 0x1C"""
    n = struct.unpack_from("<i", data, 0x14)[0]
    out = {}
    for i in range(n):
        o = 0x80 + i * 0x40
        out[struct.unpack_from("<h", data, o + 0x1C)[0]] = (o, struct.unpack_from("<3f", data, o))
    return out


def bounds(data):
    """(min, max, vertices, meshes) read from the vertex buffers themselves (flver-vertex lists only the first nine meshes)"""
    start = struct.unpack_from("<i", data, 0x0C)[0]
    nd, nm, nn, ns, nb = struct.unpack_from("<5i", data, 0x14)
    nf = struct.unpack_from("<i", data, 0x50)[0]
    at = 0x80 + nd * 0x40 + nm * 0x20 + nn * 0x80 + ns * 0x30 + nf * 0x20
    pos = []
    for i in range(nb):
        _, _, size, count, _, _, length, off = struct.unpack_from("<8i", data, at + i * 0x20)
        assert length == size * count, ("vertex buffer", i, size, count, length)
        if i % (nb // ns) == 0:  # a mesh's first stream starts with the position
            raw = np.frombuffer(data, np.uint8, length, start + off).reshape(count, size)
            pos.append(raw[:, :12].copy().view("<f4"))
    return np.min([p.min(0) for p in pos], 0), np.max([p.max(0) for p in pos], 0), sum(map(len, pos)), len(pos)


def place(path, points, reach, work):
    """adds our named points as clones of the native point 100 and puts every point on the bore line"""
    ids = {POINTS[k]: v for k, v in points.items()}
    spec = work / "dummies.json"
    spec.write_text(json.dumps({"copies": {str(i): 100 for i in ids}}))
    run("flver-dummies", path, spec)
    data = bytearray(flver_of(path))
    bore = points.get("muzzle")
    for i, (o, pos) in dummies(data).items():
        if i in ids:
            pos = ids[i]
        elif bore is not None:  # along the barrel: same share of the way to the muzzle
            pos = (float(bore[0]), pos[1], float(bore[2]))
        struct.pack_into("<3f", data, o, *map(float, pos))
    f = work / "placed.flver"
    f.write_bytes(data)
    run("binder-replace", path, 200, f)


def convert(key, number, glow):
    tag = f"{number:04d}" if number else key
    name = f"WP_A_{tag}".upper()
    work = OUT / key / "work"
    shutil.rmtree(work, ignore_errors=True)
    work.mkdir(parents=True)
    points = model_json(key, name, work, glow)
    donor = DONOR
    if not (donor / "wp_a_0600_l.partsbnd.dcx").exists():
        run("extract", "/chr/c4600.chrbnd.dcx", donor)
        for d in ("0200", "0200_l", "0600", "0600_l"):
            run("extract", f"/parts/wp_a_{d}.partsbnd.dcx", donor)
    run("unity-model", work / "model.json", work / "textures", donor / "c4600.chrbnd.dcx", work, name)
    texbnd = next(work.glob(f"{name}*_h.texbnd.dcx"), None) or next(work.glob("*.texbnd.dcx"))
    tpf = work / f"{name}.tpf"
    tpf.write_bytes(next(e for e in Binder.from_path(texbnd).entries if e.name.lower().endswith(".tpf")).get_uncompressed_data())
    front = points.get("muzzle", points.get("ground", points.get("tip")))
    reach = max(0.1, abs(float(front[1])))
    for s in ("", "_l"):
        src, tmp = donor / f"wp_a_0200{s}.partsbnd.dcx", work / f"stage{s}.partsbnd.dcx"
        shutil.copy2(src, tmp)
        run("binder-replace", tmp, 200, work / f"{name}.flver")
        out = OUT / f"wp_a_{tag}{s}.partsbnd.dcx"
        run("parts-nr", tmp, src, out, "rigid")
        run("binder-remove", out, 201)
        run("binder-set", out, 100, f"{name}{s.upper()}.tpf", tpf)
        rigid = work / "rigid.flver"
        run("binder-get", out, 200, rigid)
        run("binder-set", out, 200, f"{name}{s.upper()}.flver", rigid)
        run("parts-graft", out, donor / f"wp_a_0600{s}.partsbnd.dcx", out, f"{reach / NATIVE_REACH:.4f}")
        place(out, points, reach, work)
        print("->", out.name, out.stat().st_size // 1024, "KB", flush=True)


def check():
    """reads the finished files back: vertices, bounds, materials + textures, points"""
    import re
    import subprocess
    from soulstruct.containers.tpf import TPF
    ids = {k: v["model"] for k, v in json.loads(IDS.read_text(encoding="utf-8"))["weapons"].items()} if IDS.exists() else {}
    tool, bad = ROOT / "tools/NrTool/bin/out/NrTool.exe", []
    for d in sorted(p.parent for p in OUT.glob("*/mesh.npz")):
        key = d.name
        doc = json.loads((d / "work/model.json").read_text())
        name, info = doc["dst"], json.loads((d / "points.json").read_text())
        for s in ("", "_l"):
            path = OUT / f"wp_a_{name[5:].lower()}{s}.partsbnd.dcx"
            ents = {e.entry_id: e for e in Binder.from_path(path).entries}
            text = subprocess.run([str(tool), "flver-info", str(path)], capture_output=True, text=True, cwd=ROOT).stdout
            verts = [int(x) for x in re.findall(r"^  mesh \d+: .*? verts (\d+)", text, re.M)]
            mats = re.findall(r"^  mat \d+: '([^']+)' mtd '([^']+)'", text, re.M)
            used = {t[:-4].lower() for t in re.findall(r"= (\S+\.tif)", text)}
            have = {t.stem.lower() for t in TPF.from_bytes(bytes(ents[100].get_uncompressed_data())).textures}
            pts = dummies(flver_of(path))
            lo, hi, nv, nm = bounds(bytes(flver_of(path)))
            want = np.array([to_part(info["min"]), to_part(info["max"])])
            tests = {"entries": sorted(ents) == [100, 200], "names": all(name + s.upper() in e.name for e in ents.values()),
                     "vertices": sum(verts) == info["vertices"] == nv and nm == len(verts) and len(verts) == len(doc["meshes"]),
                     "bounds": np.allclose(lo, want.min(0), atol=2e-3) and np.allclose(hi, want.max(0), atol=2e-3),
                     "textures": bool(used) and used <= have,
                     "points": all(np.allclose(pts[POINTS[k]][1], to_part(v), atol=1e-4) for k, v in info["points"].items()),
                     "id": key not in ids or name == f"WP_A_{ids[key]:04d}"}
            fail = [k for k, ok in tests.items() if not ok]
            bad += fail
            print("ok  " if not fail else "FAIL", path.name, key, f"{sum(verts)} vertices, {len(mats)} materials ({sorted({m for _, m in mats})}), {len(have)} textures,",
                  f"bounds {lo.round(3)} .. {hi.round(3)}, points", {k: np.round(pts[k][1], 3).tolist() for k in sorted(pts) if 200 <= k < 205 or k == 100}, fail, flush=True)
    print("ALL OK" if not bad else "NOT OK")
    return not bad


if __name__ == "__main__":
    if "--check" in sys.argv:
        sys.exit(not check())
    ids = {k: v["model"] for k, v in json.loads(IDS.read_text(encoding="utf-8"))["weapons"].items()} if IDS.exists() else {}
    args = [a for a in sys.argv[1:] if not a.startswith("--")] or sorted(p.parent.name for p in OUT.glob("*/mesh.npz"))
    for a in args:
        key, _, number = a.partition("=")
        convert(key, int(number) if number else ids.get(key), "--no-glow" not in sys.argv)
