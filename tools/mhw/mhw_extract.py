"""MONSTER HUNTER: WORLD monster -> the shared intermediate files (skeleton.json, model.json, textures/*.dds) that
NrTool `unity-model` / `nr-anims` / `pack-anims` turn into a Nightreign character (as Granny / TUNG / Valheim).

    tools/.venv/Scripts/python.exe tools/mhw/mhw_extract.py em002 [--dst c6700]

Space: MHW is right-handed, Y up, a monster faces +Z (reference lab: charges travel +Z, a left snake-turn swings to
+X), centimetres. Nightreign model space is left-handed, faces -Z, metres. Conversion = mirror Z and x0.01:
points (x, y, -z), rotations (x, y, z, w) -> (-x, -y, z, w), triangle winding reversed, tangent sign flipped.
Mesh selection: LOD 1, visibility groups 0 / 90 / 100-104 (intact parts; 200-204 are the broken versions with the
wound material, kept for part breaks later). Textures from the High Resolution pack, scaled to 2048.
"""
import argparse
import json
from pathlib import Path
import sys

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(ROOT / "tools/ror2"))
import mhw_mod3  # noqa: E402
import mhw_tex  # noqa: E402
from ror2_extract import write_dds, tex_name  # noqa: E402
from ror2_unity import decompose  # noqa: E402

SCALE = 0.01
MIRROR = np.diag([1.0, 1.0, -1.0, 1.0])
VISIBLE = {0, 90, 100, 101, 102, 103, 104}
# Fin layers that visible_groups takes for spare states. Xeno'jiiva's wing membranes are 1 / 2 (their edge panels 101 / 102 hung
# in the air without them, seen in game 2026-12-25), 7 = the second foot's fins, 10 / 19 the tail's; the original draws whole wings.
LAYERS = {"em105": {1, 2, 7, 10, 19}}
# Run-time state meshes (owner 2026-11-16: "paulumu doesnt puff up"): visibility group -> Nightreign draw mask. The
# group ships with '#NN#' material names (they follow NpcParam.modelDispMask<NN>, as DS2's swapped weapon parts), hidden
# by default, and TAE 233 "Change Character Draw Mask" events show / hide it (build_mhw_enemy.py "state_mesh").
# Paolumu's group 1 is the inflated balloon: a 4.7 m sphere around the neck and chest, rigged to bones 301-324, which
# no clip scales - MHW swaps it in code at the inflate (no timeline event; the swap frame comes from the effect cue).
# Great Jagras 3 = the full belly (1 = thin). Anjanath's back sail folds on its own bones (mhw_fins.py): no mask.
# Tobi-Kadachi 5 = the charged, raised fur (its own glowing material). Anjanath 5 = the open nose (3 = calm).
STATE_MASKS = {"em110": {1: 1}, "em101": {3: 1}, "em109": {5: 1}, "em100": {5: 1}}
# Coat meshes drawn from the start and hidden for a while (Bazelgeuse's loose scale pods: 1 / 101 throat, 2 / 102 tail):
# visibility group -> draw mask, visible by default (build_mhw_enemy.py coat_events)
# also the calm twin of a state mesh, switched off while that one shows (cfg state_mesh "inverse")
COAT_MASKS = {"em118": {1: 10, 101: 10, 2: 11, 102: 11}, "em101": {1: 12}, "em100": {3: 12},
              "em108": {g: 12 for g in range(50, 55)}}  # Jyuratodus: the mud coat, five pieces
# The same mesh in two of the game's own colours: material name part -> (texture shown first, its mask by group (None = the
# rest), other texture, its mask by group). The other colour starts hidden. "glow": the hair's own emissive mask, tinted
# (the tint is an ESTIMATE, the source colour is a shader value).
COLOUR_TWINS = {
    "em103": [("thorn", "thorn_white_BM", {37: 14, 32: 15, None: 13}, "thorn_black_BM", {37: 4, 32: 6, None: 16})],
    "em023": [("__body", "BML", {None: 13}, "ikari_BM", {None: 16}), ("__fur", "hair_BML", {None: 13}, "hair_BML+hair_EM", {None: 16})]}
GOLD = (255, 200, 80)
_BLACK, _WHITE = {4: 1, 6: 1, 16: 1, 13: 0, 14: 0, 15: 0, 5: 0, 7: 0}, {13: 1, 14: 1, 15: 1, 4: 0, 6: 0, 16: 0, 5: 0, 7: 0}
# em -> clips: (bank, motion) or clip id -> [(source frame, masks)]; copy: a clip the controller plays when mode fn sets itself
LOOK_EVENTS = {
    # spikes harden white -> black when the level builds up; the dive's impact sheds them, white ones stand again as it gets up (est)
    "em103": {"copy": (4, 106), "mode": 0x101, "twins": {4: 14, 6: 15},
              "clips": {694106: [(40, _BLACK)], (2, 87): [(14, {k: 0 for k in _BLACK}), (230, _WHITE)]}},
    "em023": {"clips": {(4, 1): [(30, {16: 1, 13: 0})]}},          # INTIMIDATION, only played as he enrages (phase two, 70 % HP)
    "em100": {"clips": {29001: [(0, {12: 0, 1: 1})]}},             # the sail opens for phase two: the nose with it
}
# Part breaks with the monster's own meshes (owner: Radobaan's bone armour has to break off): part (ai.json "parts" name) ->
# (intact groups, broken groups); draw masks from 2 up, intact shown and broken hidden until the part's break clip switches
# them (build_mhw_enemy.py part_break_clips). Left is +X.
PART_MASKS = {"em114": {"head": ((130, 131), (230, 231)), "body": ((140, 141, 142), (240, 241)), "arm_l": ((110, 111), (210, 211)),
                        "arm_r": ((120, 121), (220, 221))},
              "em013": {"head": ((103,), (203,)), "wing_l": ((102,), (202,)), "wing_r": ((105,), (205,))},
              "em118": {"head": ((103,), (203,)), "body": ((104,), (204,)), "wing_l": ((106,), (206,)), "wing_r": ((105,), (205,))},
              "em002": {"head": ((101,), (201,)), "body": ((102,), (202,)), "wing_l": ((104,), (204,)), "wing_r": ((103,), (203,))},
              "em027": {"head": ((101, 102), (201, 202))},
              "em110": {"head": ((101,), (201,)), "wing_l": ((105,), (205,)), "wing_r": ((104,), (204,))},
              "em103": {"head": ((110, 111), (210, 211)), "wing_l": ((37,), (235,)), "wing_r": ((32,), (230,))}}


def part_masks(em):
    """({group: draw mask}, {part: [intact mask, broken mask]}, broken masks)"""
    groups, parts, n = {}, {}, 2
    for part, (intact, broken) in PART_MASKS.get(em, {}).items():
        groups.update({g: n for g in intact} | {g: n + 1 for g in broken})
        parts[part] = [n, n + 1]
        n += 2
    return groups, parts, {b for _, b in parts.values()}
MONSTERS = {"em002": {"name": "Rathalos", "variant": "00", "dst": "c6700",
                      "materials": {"Ch_EM002_Mt__body": ("BML", "NM"), "Ch_FakeEye_Mt__2": ("eye_BML", "eye_NM")}}}


def to_nr(local_row):
    """MHW row-major local matrix -> Nightreign (column, mirrored, metres) translation / quaternion / scale."""
    m = local_row.T.copy()
    m = MIRROR @ m @ MIRROR
    m[:3, 3] *= SCALE
    t, q, s = decompose(m)
    return [float(v) for v in t], [float(v) for v in q], [float(abs(v)) for v in s]


def mrl3_textures(path):
    """.mrl3 -> {material name hash: [bound texture paths in binding order]}. Layout: "MRL\0", u32 version 12, u32,
    u32, u32 material count, u32 texture count, u64 texture offset, u64 material offset; textures 0x110 bytes (u32 type,
    12 bytes, path[256]); materials 56 bytes (u32 type, u32 name hash = crc32(name) ^ 0xFFFFFFFF, u32 shader, u32 skin,
    u32 size, u16, u8 resource count, u8, ..., u64 data offset @48); resources 16 bytes (u64 key: low nibble 2 =
    texture, u32 1-based texture index). The first bound texture is the albedo, the second the normal map."""
    import struct
    d = Path(path).read_bytes()
    if d[:4] != b"MRL\0":
        raise ValueError(f"{path}: not an MRL3")
    mc, tc, to, mo = struct.unpack_from("<IIQQ", d, 16)
    tex = [d[to + 0x110 * i + 16:to + 0x110 * i + 272].split(b"\0")[0].decode().replace("\\", "/") for i in range(tc)]
    out = {}
    for i in range(mc):
        o = mo + 56 * i
        name_hash = struct.unpack_from("<I", d, o + 4)[0]
        size, count, doff = struct.unpack_from("<I", d, o + 16)[0], d[o + 22], struct.unpack_from("<Q", d, o + 48)[0]
        bound = []
        for k in range(min(count, size // 16, (len(d) - doff) // 16)):
            key, val = struct.unpack_from("<QI", d, doff + 16 * k)
            if key & 0xF == 2 and 0 < val <= tc:
                bound.append(tex[val - 1])
        out[name_hash] = bound
    return out


def cutout(img, share=0.25):
    """True for an alpha-tested texture: more than `share` of its texels below half alpha."""
    a = np.asarray(img.convert("RGBA"))[..., 3]
    return float(np.mean(a < 128)) > share


def write_bc7_srgb(img, path):
    sys.path.insert(0, str(ROOT / "tools/minecraft"))
    import mc_extract  # the shared BC7 sRGB writer (Valheim / Minecraft cut-out textures)
    return mc_extract._bc7_srgb(img, path)


# Tiny flat cards (20-32 vertices, zero thickness) in an intact-part group that float beside the head in the bind pose;
# owner 2026-12-14 Great Jagras "model has some spikes that float in front of it" (group 101 meshes 22-26)
STRAY_CARDS = {"em101": {22, 23, 24, 25, 26}}


def visible_groups(mats, meshes):
    """Intact-part visibility groups. 0 / 90-199 always (2xx are the broken versions); groups 1-89 are alternate STATE
    meshes (Paolumu's inflated throat, Great Jagras's full belly, Anjanath's nose, Tobi-Kadachi's charged fur): of each
    cluster of overlapping state groups only the smallest (the calm / deflated state) is kept. Groups with a wound
    ('damage') material are broken versions too (Dodogama / Vaal Hazak keep them low). ESTIMATE: MHW switches the
    states at run time; the import shows the calm one."""
    import numpy as np
    damaged = {m.visible for m in meshes if "damage" in mats[m.material].lower()}
    box = {}
    for m in meshes:
        if "shadow" in mats[m.material].lower() or m.visible in damaged:
            continue
        lo, hi = m.positions.min(0), m.positions.max(0)
        b = box.get(m.visible)
        box[m.visible] = (np.minimum(b[0], lo), np.maximum(b[1], hi)) if b else (lo, hi)
    keep = {g for g in box if g == 0 or 100 <= g < 200}
    # 90-99 are the eye variants (Anjanath / Nergigante: 90 open, 95 the closed lids): only the default one, the lowest
    # (owner test 2026-11-06: Anjanath's eyes were closed all the time - both sets drawn, the lids on top)
    # a state-numbered group with a broken twin at the same place (Xeno'jiiva 3 / 203, 5 / 205, 7 / 207: horns, claws) is an
    # intact part, not an alternate state: it was left out whenever it overlapped a smaller group
    every = {}
    for m in meshes:
        lo, hi = m.positions.min(0), m.positions.max(0)
        b = every.get(m.visible)
        every[m.visible] = (np.minimum(b[0], lo), np.maximum(b[1], hi)) if b else (lo, hi)
    keep |= {g for g in box if 0 < g < 90 and 200 + g in every and np.abs(sum(box[g]) - sum(every[200 + g])).max() < 40}
    eyes = sorted(g for g in box if 90 <= g < 100)
    keep |= set(eyes[:1])
    states = sorted(g for g in box if 0 < g < 90)
    vol = {g: float(np.prod(np.maximum(box[g][1] - box[g][0], 1.0))) for g in states}  # cm, 1 cm floor

    def overlap(a, b):
        inter = np.prod(np.clip(np.minimum(box[a][1], box[b][1]) - np.maximum(box[a][0], box[b][0]), 0, None))
        return inter / min(vol[a], vol[b]) > 0.3
    left = set(states)
    while left:
        g = min(left)
        cluster, grow = {g}, True
        while grow:
            grow = False
            for h in list(left - cluster):
                if any(overlap(h, c) for c in cluster):
                    cluster.add(h)
                    grow = True
        keep.add(min(cluster, key=lambda c: (vol[c], c)))
        left -= cluster
    return keep


def auto_materials(src, em, variant, mats, damage=False):
    """mod3 material -> (albedo, normal) .tex stems in the monster's mod folder, from the .mrl3 bindings; the older
    name heuristic below is the fallback."""
    import zlib
    mrl = src / f"{em}_{variant}.mrl3"
    if mrl.exists():
        binds = mrl3_textures(mrl)
        own = {p.stem for p in src.glob("*.tex")}
        out = {}
        for name in set(mats):
            if damage != ("damage" in name.lower()) or not damage and any(k in name.lower() for k in ("shadow", "invalid", "fakesphere", "_test")):
                continue
            bound = [Path(t).name for t in binds.get(zlib.crc32(name.encode()) ^ 0xFFFFFFFF, [])]
            albedo = next((t for t in bound if t in own and t.split("_")[-1] in ("BM", "BML") and "NoImage" not in t), None)
            normal = next((t for t in bound if t in own and t.endswith("_NM") and "NoImage" not in t), None)
            if albedo:
                out[name] = ("@" + albedo, "@" + (normal or albedo.rsplit("_", 1)[0] + "_NM"))
        if out:
            return out
    if damage:
        return {}
    return auto_materials_by_name(src, em, variant, mats)


def auto_materials_by_name(src, em, variant, mats):
    """mod3 material -> (albedo, normal) texture suffixes, for a monster without a reviewed MONSTERS entry: a material
    whose name shares a token with a texture set (<em>_<variant>_<token>_BML.tex) uses it, eye materials use the eye
    set, everything else the main body set (<em>_<variant>_BML / _NM)."""
    stems = {p.stem[len(f"{em}_{variant}_"):] for p in src.glob(f"{em}_{variant}_*.tex")}
    out = {}
    for name in set(mats):
        if any(k in name.lower() for k in ("shadow", "invalid", "damage", "fakesphere", "_test")):
            continue  # shadow proxies, wound overlays (part breaks), the eye-reflection sphere: not drawn
        tokens = [t.lower() for t in name.replace("__", "_").split("_") if t]
        pick = next((t for t in tokens if f"{t}_BML" in stems and f"{t}_NM" in stems), None)
        if pick is None and any("eye" in t for t in tokens) and "eye_BML" in stems:
            pick = "eye"
        if pick is not None:
            out[name] = (f"{pick}_BML", f"{pick}_NM" if f"{pick}_NM" in stems else "NM")
        elif "BML" in stems and "NM" in stems:
            out[name] = ("BML", "NM")
    return out


def extract(em, dst=None):
    cfg = MONSTERS.get(em) or {"name": em, "variant": "00", "dst": dst}
    dst = dst or cfg["dst"]
    if not dst:
        raise ValueError(f"{em}: no MONSTERS entry; pass --dst cXXXX (a free Nightreign character id)")
    src = ROOT / "extracted/mhw/files/em" / em / cfg["variant"] / "mod"
    out = ROOT / "extracted/mhw" / em
    (out / "textures").mkdir(parents=True, exist_ok=True)
    skel, remap, mats, meshes = mhw_mod3.read(src / f"{em}_{cfg['variant']}.mod3")
    if "materials" not in cfg:
        cfg = {**cfg, "materials": auto_materials(src, em, cfg["variant"], mats)}
        print(f"{em}: materials (auto) {cfg['materials']}")
    names = ["Master"] + [f"b{b.function:03d}" if b.function >= 0 else f"n{b.index:03d}" for b in skel]
    parents = [-1] + [0 if b.parent < 0 else b.parent + 1 for b in skel]
    trs = [([0.0, 0.0, 0.0], [0.0, 0.0, 0.0, 1.0], [1.0, 1.0, 1.0])] + [to_nr(b.local) for b in skel]
    nodes = [{"name": n, "parent": p, "t": t, "q": q, "s": s} for n, p, (t, q, s) in zip(names, parents, trs)]
    (out / "skeleton.json").write_text(json.dumps({"bones": [
        {"name": n, "path": n, "lock_translation": False, "parent": p, "t": [*t, 0.0], "r": q, "s": [*s, 0.0]}
        for n, p, (t, q, s) in zip(names, parents, trs)], "model_scale": 1.0,
        "functions": {str(b.function): b.index + 1 for b in skel if b.function >= 0},
        "source": f"MONSTER HUNTER: WORLD {em}_{cfg['variant']} ({cfg['name']})"}, indent=1))
    textures, materials, out_meshes = {}, [], []

    cutouts = set()

    def texture(suffix, role):
        tname = tex_name(f"{dst}_{suffix.lstrip('@').replace(f'{em}_', '')}")
        if tname not in textures:
            suffix, _, glow = suffix.partition("+")
            path = src / (f"{suffix[1:]}.tex" if suffix.startswith("@") else f"{em}_{cfg['variant']}_{suffix}.tex")
            if not path.exists():  # no own normal map: a flat one is not shipped, reuse the body's
                path = next(src.glob(f"{em}_{cfg['variant']}*_NM.tex"))
            img = mhw_tex.read(path)
            if glow:
                base, lit = np.asarray(img.convert("RGBA")).astype(float), mhw_tex.read(src / f"{em}_{cfg['variant']}_{glow}.tex").convert("L").resize(img.size)
                lit = np.asarray(lit)[..., None] / 255.0
                base[..., :3] = base[..., :3] * (1 - lit) + np.array(GOLD) * lit
                from PIL import Image as Im
                img = Im.fromarray(base.round().astype(np.uint8), "RGBA")
            elif any(suffix.endswith(t[k]) for t in COLOUR_TWINS.get(em, []) for k in (1, 3)) and "hair" not in suffix:
                img = img.convert("RGB")  # its alpha is a blend mask, not a cut-out
            if max(img.size) > 2048:
                from PIL import Image
                k = 2048 / max(img.size)
                img = img.resize((int(img.size[0] * k), int(img.size[1] * k)), Image.LANCZOS)
            if role == "albedo" and cutout(img):
                # Hair / fur cards and overlay layers (Behemoth's mane, Rajang's fur, Tobi-Kadachi's fur, Xeno'jiiva's
                # vessels): MHW alpha-tests them (70-93 % of the texels transparent; body maps 0-4 %). Drawn opaque
                # they were broken sheets / white wings (owner test 2026-11-06). Alpha kept (BC7 sRGB, as Valheim's hair)
                textures[tname] = write_bc7_srgb(img, out / "textures" / f"{tname}.dds")
                cutouts.add(tname)
            else:
                textures[tname] = write_dds(img, out / "textures" / f"{tname}.dds", "n" if role == "normal" else "a")
        return tname

    # Rathalos keeps its reviewed set; Deviljho's fixed set left out group 10, its whole body (owner test 2026-11-06:
    # "his body is invisible, you can only see its spikes and chin"), so it uses the shared rule like the roster
    visible = cfg.get("visible") or (VISIBLE if em == "em002" else visible_groups(mats, meshes))
    visible = set(visible) | LAYERS.get(em, set())
    break_groups, break_parts, broken_masks = part_masks(em)
    if break_groups:  # the broken versions' wound materials
        cfg = {**cfg, "materials": {**auto_materials(src, em, cfg["variant"], mats, damage=True), **cfg["materials"]}}
    masks = {**STATE_MASKS.get(em, {}), **COAT_MASKS.get(em, {}), **break_groups}
    twins, twin_hidden = [], set()
    for m in meshes:
        pair = next((t for t in COLOUR_TWINS.get(em, []) if t[0] in mats[m.material]), None)
        if not pair or m.visible not in visible and m.visible not in masks:
            twins.append((m, None, None))
            continue
        for colour, by_group in ((pair[1], pair[2]), (pair[3], pair[4])):
            twins.append((m, colour, by_group.get(m.visible, by_group[None])))
        twin_hidden.add(pair[4].get(m.visible, pair[4][None]))
    for m, colour, own_mask in twins:
        mat_name = mats[m.material]
        if (m.visible not in visible and m.visible not in masks) or mat_name not in cfg["materials"]:
            continue
        if m.index in STRAY_CARDS.get(em, ()):
            continue
        albedo, normal = cfg["materials"][mat_name]
        if "damage" in albedo.lower() and m.visible not in break_groups:  # a wound overlay under a plain material name (Behemoth Mt__5): part breaks only
            continue
        alb = texture(f"@{em}_{cfg['variant']}_{colour}" if colour else albedo, "albedo")
        cut = alb in cutouts
        mask = f"#{own_mask:02d}#" if own_mask else f"#{masks[m.visible]:02d}#" if m.visible in masks else ""
        entry = {"name": mask + tex_name(f"{dst}_{mat_name}"), "albedo": alb, "normal": texture(normal, "normal"),
                 "emissive": None, "cull": 0 if cut else 2, "alpha_cutoff": 0.5 if cut else None}
        if entry not in materials:
            materials.append(entry)
        pos = m.positions * SCALE * np.array([1, 1, -1])
        nrm = m.normals * np.array([1, 1, -1])
        nrm /= np.maximum(np.linalg.norm(nrm, axis=1, keepdims=True), 1e-9)
        tdir = m.tangents[:, :3] * np.array([1, 1, -1])
        tdir /= np.maximum(np.linalg.norm(tdir, axis=1, keepdims=True), 1e-9)
        tan = np.c_[tdir, -np.where(m.tangents[:, 3] < 0, -1.0, 1.0)]
        k = min(4, m.weights.shape[1])
        order = np.argsort(-m.weights, axis=1)[:, :k]
        w = np.take_along_axis(m.weights, order, 1)
        ids = np.take_along_axis(m.bone_ids, order, 1) + 1
        w /= np.maximum(w.sum(1, keepdims=True), 1e-9)
        pad = 4 - k
        bi = np.c_[ids, np.zeros((len(ids), pad), int)].astype(int)
        bw = np.c_[w, np.zeros((len(w), pad))]
        out_meshes.append({"material": materials.index(entry), "renderer": f"mesh{m.index:02d}_v{m.visible}" + (f"_{own_mask}" if own_mask else ""),
                           "positions": pos.round(6).tolist(), "normals": nrm.round(5).tolist(), "tangents": tan.round(5).tolist(),
                           "uvs": m.uvs[0].round(6).tolist(), "bone_indices": bi.tolist(), "bone_weights": bw.round(5).tolist(),
                           "triangles": m.triangles[:, [0, 2, 1]].tolist()})
    # height / extent from the always-drawn meshes (a hidden state mesh - Paolumu's balloon - must not size the capsule)
    hidden = {f"#{k:02d}#" for k in {*STATE_MASKS.get(em, {}).values(), *broken_masks, *twin_hidden}}
    allp = np.concatenate([np.array(x["positions"]) for x in out_meshes if materials[x["material"]]["name"][:4] not in hidden])
    model = {"dst": dst, "nodes": nodes, "meshes": out_meshes, "materials": materials, "textures": textures, "dummies": [],
             "dummy_names": {}, "model_scale": 1.0, "nr_scale": 1.0, "body_fx": [], "model_prefab": f"{em}_{cfg['variant']}",
             "height_m": round(float(allp[:, 1].max()), 3),
             "state_masks": sorted({*STATE_MASKS.get(em, {}).values(), *broken_masks, *twin_hidden}), "part_masks": break_parts}
    (out / "model.json").write_text(json.dumps(model))
    print(f"{cfg['name']} -> {out}: {len(nodes)} nodes, {len(out_meshes)} meshes, {sum(len(x['positions']) for x in out_meshes)} "
          f"vertices, {len(materials)} materials, {len(textures)} textures, height {model['height_m']} m, "
          f"z {allp[:, 2].min():.2f}..{allp[:, 2].max():.2f} m")
    return out


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("em", nargs="?", default="em002")
    ap.add_argument("--dst")
    a = ap.parse_args()
    extract(a.em, a.dst)
