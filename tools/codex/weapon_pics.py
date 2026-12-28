"""Pictures of the imported weapons for the codex menu -> data/codex/pics/weapons/<key>.etdi (512 px on the long side, transparent).

    tools/.venv/Scripts/python.exe tools/codex/weapon_pics.py [key ...] [--sheet <png>]
Keys: the ones ImportedWeapons() in src/lab/lab.cpp gives out. Sources: the icon pictures the project drew (guns, strikes, Minecraft, Valheim),
the staged Monster Hunter models (rendered here with tools/nightwatch/models/preview.py) and ELDEN RING's own item pictures
(MENU_Knowledge_<iconId>, from the owner's files in extracted/weapons/source/ER). Prints the keys without a picture."""
import io
import json
from pathlib import Path
import struct
import sys

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "tools" / p) for p in ("nightwatch/models", "nightwatch/data", "weapons", "mhw")]
OUT = ROOT / "data/codex/pics/weapons"
MHW = ROOT / "extracted/mhw/weapons"
PX = 512
read = lambda p: json.loads(Path(p).read_text(encoding="utf-8-sig"))


def catalogue():
    """key -> (kind, what the picture is made from)"""
    out, data = {}, ROOT / "data/weapons"
    for w in read(data / "er_weapons.json")["weapons"]:
        out[w["key"]] = ("er", w)
    for f in sorted(data.glob("*.json")):
        j = read(f)
        if not isinstance(j, dict) or not isinstance(j.get("weapon"), dict):
            continue
        w = j["weapon"]
        if f.stem.startswith("mhw_"):
            out[f.stem] = ("mhw", w["model"])
            out |= {v["key"]: ("mhw", v["model"]) for v in j.get("variants", [])}
        else:
            out[f.stem] = ("icon", w["icon"])
    out |= {v["key"]: ("mhw", v["model"]) for v in read(data / "variants.json")["weapons"]}
    icons = read(ROOT / "data/nightwatch_ids.json")["goods_icons"]
    out |= {k: ("icon", icons.get(k, 0)) for k in read(ROOT / "data/nightwatch_callins.json")["callins"]}
    return out


def dds(data):
    """Pillow cannot open the _SRGB twins of BC1-3: same blocks, so name the plain format"""
    data = bytearray(data)
    if data[84:88] == b"DX10" and data[128] in (72, 75, 78):
        data[128] -= 1
    return Image.open(io.BytesIO(bytes(data)))


def drawn(key, icon):
    if key.startswith(("nw_", "ar_")) and (im := gun(key)):
        return im
    for p in [ROOT / f"assets/nightwatch/{d}/{key}.png" for d in ("icons_v2", "icons")] + [ROOT / f"extracted/viking/icons/{key.removeprefix('mc_')}.png"]:
        if p.exists():
            return Image.open(p).convert("RGBA")
    for d in ("block", "nightwatch"):
        p = ROOT / f"extracted/{d}/data/icons/menu/mhw_icon_{icon}_hi.dds"
        if p.exists():
            return Image.open(p).convert("RGBA")
    return None


def groups(folder):
    """model.json -> what preview.render takes"""
    doc = read(folder / "model.json")
    out, tex = {}, {}
    for i, m in enumerate(doc["materials"]):
        parts = [x for x in doc["meshes"] if x["material"] == i and x["triangles"]]
        if not parts:
            continue
        base = np.cumsum([0] + [len(x["positions"]) for x in parts])
        out[i] = {k: np.concatenate([np.array(x[k], float) for x in parts]) for k in ("positions", "normals", "tangents", "uvs")}
        out[i]["triangles"] = np.concatenate([np.array(x["triangles"]) + b for x, b in zip(parts, base)])
        load = lambda n: np.asarray(dds((folder / "textures" / f"{n}.dds").read_bytes()).convert("RGB").resize((1024, 1024), Image.BOX))
        albedo = load(m["albedo"])
        flat = np.full((4, 4, 3), (128, 128, 255), np.uint8)
        tex[i] = {"a": albedo, "n": flat, "m": np.full((4, 4), 90, np.uint8), "e": load(m["emissive"]) if m.get("emissive") else None}
    return out, tex


def lifted(im):
    """brighter: looked at on a dark panel"""
    im = im.crop(im.getbbox())
    c = np.clip(np.asarray(im.convert("RGB"), float) / 255 * 1.2, 0, 1) ** 0.72
    out = Image.fromarray((c * 255).astype(np.uint8))
    out.putalpha(im.getchannel("A"))
    return out


def gun(key):
    """the view of make_icons.gun, without its dark tile"""
    models = ROOT / "extracted/nightwatch/models_v2"
    if not (models / key).exists():
        return None
    from build_guns import load_sheets
    from hand import groups_of
    from preview import render
    short = key in ("ar_curfew", "ar_ironvow", "ar_kingsfall", "nw_kilnmouth")
    im = render(groups_of(models / key), load_sheets(models / "textures"), (1400, 1000), yaw=72 if short else 78, pitch=10, ss=2,
                light=(-0.2, 0.8, 0.75), alpha=True)
    return lifted(im).rotate(26 if short else 40, Image.BICUBIC, expand=True)


def rendered(folder, turn=0):
    from preview import render
    g, tex = groups(folder)
    p = np.concatenate([x["positions"] for x in g.values()])
    size = np.ptp(p, axis=0)                   # look along the thinnest of the two sides, the length (y) upright
    im = render(g, tex, (900, 1300), yaw=(62 if size[0] < size[2] else 0) + 14 + turn, pitch=8, ss=2, cull=False, light=(-0.2, 0.8, 0.75), alpha=True)
    return lifted(im)


def monster_hunter(model):
    folder = MHW / f"wp_a_{model}"
    if not (folder / "model.json").exists():
        return None
    im = rendered(folder).rotate(-35, Image.BICUBIC, expand=True)
    im = im.crop(im.getbbox())
    if model == 9149 or not (folder / "left/model.json").exists():   # 9149: its shield is one untextured white ring
        return im
    left = rendered(folder / "left", 180).rotate(35, Image.BICUBIC, expand=True)   # the pair: shield / second blade, crossed
    left = left.crop(left.getbbox())
    w, h = im.width + int(left.width * 0.55), max(im.height, left.height)
    out = Image.new("RGBA", (w, h))
    out.alpha_composite(left, (0, (h - left.height) // 2))
    out.alpha_composite(im, (w - im.width, (h - im.height) // 2))
    return out


def elden_ring(weapons):
    """key -> picture, read from the owner's ELDEN RING menu files"""
    import er_weapons
    from soulstruct.containers import Binder
    from soulstruct.containers.tpf import TPF
    source = er_weapons.Sources()
    icon = {k: source.params.fields("EquipParamWeapon", w["source"])["iconId"] for k, w in weapons.items()}
    solo = ROOT / "extracted/weapons/source/ER/menu/hi/00_solo"
    b = Binder.from_bytes(solo.with_suffix(".tpfbhd").read_bytes(), bdt_data=solo.with_suffix(".tpfbdt").read_bytes())
    entries = {e.name.lower(): e for e in b.entries}
    out = {}
    for k, i in icon.items():
        e = entries.get(f"menu_knowledge_{i:05d}.tpf.dcx")
        if e:
            out[k] = dds(TPF.from_bytes(e.get_uncompressed_data()).textures[0].data).convert("RGBA")
    return out


def save(key, im):
    box = im.getchannel("A").point(lambda v: 255 if v > 6 else 0).getbbox()
    im = im.crop(box) if box else im
    k = PX / max(im.size)
    im = im.resize((max(1, round(im.width * k)), max(1, round(im.height * k))), Image.LANCZOS)
    (OUT / f"{key}.etdi").write_bytes(b"ETDI" + struct.pack("<II", *im.size) + im.tobytes())
    return im


def main():
    argv, sheet = sys.argv[1:], None
    if "--sheet" in argv:
        i = argv.index("--sheet")
        sheet = argv[i + 1]
        del argv[i:i + 2]
    todo = {k: v for k, v in catalogue().items() if not argv or k in argv}
    OUT.mkdir(parents=True, exist_ok=True)
    er = {k: w for k, (kind, w) in todo.items() if kind == "er"}
    er = elden_ring(er) if er else {}
    done, missing = {}, []
    for key, (kind, what) in todo.items():
        im = er.get(key) if kind == "er" else monster_hunter(what) if kind == "mhw" else drawn(key, what)
        if im is None:
            missing.append(key)
        else:
            done[key] = save(key, im)
    print(f"{len(done)} pictures -> {OUT}; without one: {', '.join(missing) or 'none'}")
    if sheet:
        from PIL import ImageDraw
        page = Image.new("RGBA", (12 * 160, (len(done) + 11) // 12 * 175), (38, 40, 48, 255))
        for n, (key, im) in enumerate(done.items()):
            im = im.copy()
            im.thumbnail((152, 152))
            x, y = n % 12 * 160, n // 12 * 175
            page.alpha_composite(im, (x + (160 - im.width) // 2, y + 4))
            ImageDraw.Draw(page).text((x + 4, y + 158), key[:25], fill="white")
        page.convert("RGB").save(sheet)


if __name__ == "__main__":
    main()
