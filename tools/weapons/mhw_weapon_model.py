"""MHW weapon model (.mod3 + textures) -> Nightreign weapon parts (wp_a_<id>.partsbnd.dcx + _l).

    tools/.venv/Scripts/python.exe tools/weapons/mhw_weapon_model.py wp/two/bs_two001/mod/bs_two001 9100 --grip -42 --scale 0.69 --capsule 242

Space: MHW (cm, right-handed, +Z) -> NR (mirror Z, metres) as for monsters, then turned so the blade runs down -Y like
Nightreign's own weapons (wp_a_0200: grip at the origin, blade along -Y), grip (MHW z, cm) moved to the origin.
Pipeline: model JSON (one rigid node, C[AMSN] material with the weapon's BML albedo / NM normal) -> NrTool unity-model
(the monster importer's verified FLVER / texture path) -> NrTool parts-nr rigid (NR weapon part layout) -> packed into
Nightreign's wp_a_0200 binder (entry 100 TPF, 200 FLVER; its 201 second blade removed), entries renamed. With --left, mhw_pair_parts.py then
packs the second piece as entry 201 of both files.
"""
import argparse
import json
from pathlib import Path
import shutil
import subprocess
import sys

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools/mhw"))
sys.path.insert(0, str(ROOT / "tools/eldenring"))
import mhw_mod3  # noqa: E402
import mhw_tex  # noqa: E402
from mhw_extract import write_dds, mrl3_textures  # noqa: E402

TOOL = ROOT / "tools/NrTool/bin/out/NrTool.exe"
FILES = ROOT / "extracted/mhw/files"
OUT = ROOT / "extracted/mhw/weapons"


def run(*args):
    r = subprocess.run([str(TOOL), *map(str, args)], capture_output=True, text=True, cwd=ROOT)
    if r.returncode:
        raise RuntimeError(f"NrTool {args[0]}: {(r.stdout + r.stderr)[-1500:]}")
    return r.stdout


FLIPS = {"none": np.diag([1.0, 1.0, 1.0]), "x": np.diag([1.0, -1.0, -1.0]), "z": np.diag([-1.0, -1.0, 1.0])}


def to_nr(v, grip_cm, point=True, scale=1.0, flip="none"):
    """MHW points / directions (N x 3) -> NR weapon space."""
    v = np.asarray(v, float) * np.array([1.0, 1.0, -1.0])
    if point:
        v = v * 0.01 * scale
    # blade (+Z in MHW -> -Z after the mirror) down -Y: (x, y, z) -> (x, z, -y)
    out = np.c_[v[:, 0], v[:, 2], -v[:, 1]]
    if point:
        out[:, 1] -= -grip_cm * 0.01 * scale
    # the game holds the weapon frame 180 degrees from the retarget's R_Weapon prediction (blade drawn upward in the
    # drawn idle): turn the model about x or z so the blade comes out of the hand as in MHW
    return out @ FLIPS[flip].T


def build(stem, model_id, grip_cm, work, scale=1.0, flip="none", tag=""):
    skel, _, mats, meshes = mhw_mod3.read(FILES / f"{stem}.mod3")
    tex = mrl3_textures(FILES / f"{stem}.mrl3")
    name = f"WP_A_{model_id:04d}{tag}"  # tag: the left-hand piece's own texture / material names
    (work / "textures").mkdir(parents=True, exist_ok=True)
    # first material binding with a real albedo + normal
    bound = next(v for v in tex.values() if len(v) > 1 and not v[1].startswith("Assets/"))
    textures = {}
    for role, path, suffix in (("albedo", bound[0], "a"), ("normal", bound[1], "n")):
        tname = f"{name}_{suffix}"
        img = mhw_tex.read(FILES / f"{path}.tex")
        textures[tname] = write_dds(img, work / "textures" / f"{tname}.dds", suffix)
    material = {"name": name, "albedo": f"{name}_a", "normal": f"{name}_n", "emissive": None, "cull": 2, "alpha_cutoff": None}
    out_meshes = []
    for m in meshes:
        if mats[m.material].lower().startswith("shadow"):
            continue
        pos = to_nr(m.positions, grip_cm, scale=scale, flip=flip)
        nrm = to_nr(m.normals, 0, point=False, flip=flip)
        nrm /= np.maximum(np.linalg.norm(nrm, axis=1, keepdims=True), 1e-9)
        tdir = to_nr(m.tangents[:, :3], 0, point=False, flip=flip)
        tdir /= np.maximum(np.linalg.norm(tdir, axis=1, keepdims=True), 1e-9)
        tan = np.c_[tdir, -np.where(m.tangents[:, 3] < 0, -1.0, 1.0)]
        n = len(pos)
        out_meshes.append({"material": 0, "renderer": f"mesh{m.index:02d}", "positions": pos.round(6).tolist(),
                           "normals": nrm.round(5).tolist(), "tangents": tan.round(5).tolist(),
                           "uvs": m.uvs[0].round(6).tolist(), "bone_indices": [[0, 0, 0, 0]] * n,
                           "bone_weights": [[1.0, 0, 0, 0]] * n, "triangles": m.triangles[:, [0, 2, 1]].tolist()})
    allp = np.concatenate([np.array(x["positions"]) for x in out_meshes])
    model = {"dst": name, "nodes": [{"name": name, "parent": -1, "t": [0, 0, 0], "q": [0, 0, 0, 1], "s": [1, 1, 1]}],
             "meshes": out_meshes, "materials": [material], "textures": textures, "dummies": [], "dummy_names": {},
             "model_scale": 1.0, "nr_scale": 1.0, "body_fx": [], "model_prefab": stem, "height_m": float(allp[:, 1].max()),
             "state_masks": []}
    (work / "model.json").write_text(json.dumps(model))
    print(f"{stem}: {sum(len(m['positions']) for m in out_meshes)} vertices, y {allp[:, 1].min():.2f}..{allp[:, 1].max():.2f} m")
    return name


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("stem")
    ap.add_argument("model_id", type=int)
    ap.add_argument("--grip", type=float, default=-60.0, help="grip position along MHW z (cm)")
    ap.add_argument("--scale", type=float, default=1.0,
                    help="model scale: MHW draws the Great Sword at ~0.52 of its mod3 size (reference-lab screenshot: "
                         "sword ~ the hunter's height), times the retarget's c0000 / hunter ratio 1.14")
    ap.add_argument("--flip", choices=sorted(FLIPS), default="none", help="180-degree turn of the model (see to_nr)")
    ap.add_argument("--capsule", type=float, default=200.0, help="MHW attack capsule length along the blade (cm)")
    ap.add_argument("--left", help="mod3 stem of the LEFT-hand piece (shield / second blade): the _l part is built from "
                                   "it (a paired item shows _l in the left hand)")
    a = ap.parse_args()
    work = OUT / f"wp_a_{a.model_id:04d}"
    if work.exists():
        shutil.rmtree(work)
    work.mkdir(parents=True)
    name = build(a.stem, a.model_id, a.grip, work, a.scale, a.flip)
    left_flver = None
    if a.left:  # the left-hand piece as its own FLVER (same pipeline, its own work folder and textures)
        lwork = work / "left"
        lwork.mkdir()
        lname = build(a.left, a.model_id, a.grip, lwork, a.scale, a.flip, tag="S")
    donor = work / "donor"
    run("extract", "/chr/c4600.chrbnd.dcx", donor)
    run("extract", "/parts/wp_a_0200.partsbnd.dcx", donor)
    run("extract", "/parts/wp_a_0200_l.partsbnd.dcx", donor)
    run("unity-model", work / "model.json", work / "textures", donor / "c4600.chrbnd.dcx", work, name)
    if a.left:
        run("unity-model", lwork / "model.json", lwork / "textures", donor / "c4600.chrbnd.dcx", lwork, lname)
        left_flver = lwork / f"{lname}.flver"
        ltexbnd = next(lwork.glob(f"{lname}*_h.texbnd.dcx"), None) or next(lwork.glob("*.texbnd.dcx"))
        ltpf = lwork / f"{lname}.tpf"
        from soulstruct.containers import Binder as _B
        ltpf.write_bytes(next(e for e in _B.from_path(ltexbnd).entries if e.name.lower().endswith(".tpf")).get_uncompressed_data())
    flver = work / f"{name}.flver"
    texbnd = next(work.glob(f"{name}*_h.texbnd.dcx"), None) or next(work.glob("*.texbnd.dcx"))
    tpf = work / f"{name}.tpf"
    from soulstruct.containers import Binder
    tpf.write_bytes(next(e for e in Binder.from_path(texbnd).entries if e.name.lower().endswith(".tpf")).get_uncompressed_data())
    for suffix in ("", "_l"):
        src = donor / f"wp_a_0200{suffix}.partsbnd.dcx"
        tmp = work / f"stage{suffix}.partsbnd.dcx"
        shutil.copy2(src, tmp)
        part_name = f"{name}{suffix.upper()}"
        # unity-model's FLVER in a binder so parts-nr can rebuild it rigid on the donor's layouts
        run("binder-replace", tmp, 200, left_flver if (suffix == "_l" and left_flver) else flver)
        run("parts-nr", tmp, src, tmp.with_name(f"rigid{suffix}.partsbnd.dcx"), "rigid")
        out = ROOT / "extracted/mhw/weapons" / f"wp_a_{a.model_id:04d}{suffix}.partsbnd.dcx"
        shutil.copy2(tmp.with_name(f"rigid{suffix}.partsbnd.dcx"), out)
        run("binder-remove", out, 201)
        run("binder-set", out, 100, f"{part_name}.tpf", ltpf if (suffix == "_l" and left_flver) else tpf)
        flv = work / "rigid.flver"
        run("binder-get", out, 200, flv)
        run("binder-set", out, 200, f"{part_name}.flver", flv)
        # nodes + dummies (hit capsule / trail / effect points) of Nightreign's greatsword wp_a_0600, stretched so its
        # hit dummy 100 (1.124 m) lands where MHW's own capsule ends (200 cm)
        run("extract", f"/parts/wp_a_0600{suffix}.partsbnd.dcx", donor)
        reach = a.capsule * 0.01 * a.scale / 1.124 * (-1 if a.flip != "none" else 1)
        run("parts-graft", out, donor / f"wp_a_0600{suffix}.partsbnd.dcx", out, f"{reach:.4f}")
        print("->", out)
    if a.left:
        import mhw_pair_parts
        mhw_pair_parts.pair(a.model_id)


if __name__ == "__main__":
    main()
