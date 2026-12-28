"""MONSTER HUNTER: WORLD button guide + effect sprites for the DLL's MHW mode (docs/MHW_GREATSWORD.md).

MHW's top-right button guide ("what can I press now") is data:
  common/ui/buttonGuideWp00.bgwd  Great Sword action id (the weapon's action table, set 3 in the reference lab dump)
                                  -> guide set; 10-byte header (magic, u16 version, u32 count), 14-byte entries
                                  (u8, u32 action, u32 set, u32, u8)
  common/ui/buttonGuide.bgd       guide sets: 10-byte header, 188-byte sets (u32 id, u32 flags, 10 lines of 18 bytes:
                                  i32 text, u32 button, u32 join, u32 second button, u16 flags; button 0x23 = none)
  common/ui/buttonGuide_eng.gmd   the texts (GUIDE_TWO_*: Charged Slash, Tackle, ...), text = entry index
Button ids, pinned with the Great Sword's known controls (Wide Slash = Circle, Rising Slash = Triangle + Circle, guard
combo Guard > Kick > Tackle = R2 > Triangle > Triangle): 0x0 Circle, 0x2 Cross, 0x6 Triangle, 0x7 Triangle (hold),
0x9 left stick (MHW's action graph: "triangle + lever" -> Strong / True charge after a charged slash; was taken
for R2 at first), 0x22 Triangle (release); join 2 = "+". Lines for systems MHW mode does not have (slinger, sheathe, kick
direction, aerial) are left out. Glyphs: MHW's own Xbox / mouse / keyboard icons (ui/common/tex/button_win_ID.tex,
64 px cells). Effect sprites: MHW's common light textures (vfx/dds/cm/cm_light), luminance -> alpha.

    tools/.venv/Scripts/python.exe tools/weapons/mhw_gs_hud.py
"""
import json
from pathlib import Path
import struct
import sys

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools/mhw"))
import mhw_tex  # noqa: E402

FILES = ROOT / "extracted/mhw/files"
UI = FILES / "common/ui"
OUT = ROOT / "mod/mhw_gs"
NONE = 0x23
# MHW button id -> (Xbox glyph, PC glyph, modifier)
BUTTONS = {0x0: ("B", "RMB", ""), 0x2: ("A", "Space", ""), 0x6: ("Y", "LMB", ""), 0x7: ("Y", "LMB", "hold"),
           0x9: ("LS", "W", ""), 0x22: ("Y", "LMB", "release")}
# glyph -> (row, col) in the 64 px grid; PC glyphs sit in the second 2048 px of the atlas
PAD = {"B": (0, 0), "A": (0, 1), "Y": (0, 2), "X": (0, 3), "LB": (1, 4), "RB": (1, 5), "LT": (1, 6), "RT": (1, 7)}
KBM = {"LMB": (0, 1), "RMB": (0, 2), "Shift": (2, 0), "Ctrl": (2, 1), "Space": (4, 0), "W": (10, 7)}
# Great Sword actions (reference lab action table) the DLL's roles map to; see mhw_weapon.cpp GuideSet()
SETS = {"neutral": 75, "charge": 76, "charge_strong": 90, "vslash": 77, "strong_vslash": 92, "tcs": 82,
        "wide_slash": 78, "wide_slash2": 95, "strong_wide": 89, "rising_slash": 79, "rising_slash2": 96,
        "side_blow": 88, "side_blow2": 97, "tackle": 80, "tackle2": 94, "dodge": 84, "jumping_wide": 81, "guard": 83}
LIGHTS = {"glint": 12, "glow": 2, "ring": 16, "star": 10, "burst": 7}


def gmd(path):
    d = path.read_bytes()
    kc, sc, kbs, sbs, nl = struct.unpack_from("<IIIII", d, 0x14)
    o = 0x28 + nl + 1
    ents = [struct.unpack_from("<iIIIqq", d, o + 0x20 * i) for i in range(kc)]
    o += 0x20 * kc + 0x800
    keys = d[o:o + kbs].split(b"\0")[:kc]
    o += kbs
    strs = d[o:o + sbs].split(b"\0")[:sc]
    texts = [strs[e[0]].decode("utf8", "replace") for e in ents]
    return [k.decode() for k in keys], texts


def guide_sets():
    d = (UI / "buttonGuide.bgd").read_bytes()
    n = struct.unpack_from("<I", d, 6)[0]
    return [[struct.unpack_from("<iIIIH", d, 10 + 188 * i + 8 + 18 * k) for k in range(10)] for i in range(n)]


def weapon_table():
    d = (UI / "buttonGuideWp00.bgwd").read_bytes()
    n = struct.unpack_from("<I", d, 6)[0]
    return {e[1]: e[2] for e in (struct.unpack_from("<BIIIB", d, 10 + 14 * i) for i in range(n))}


def etdi(img, path):
    img = img.convert("RGBA")
    path.write_bytes(b"ETDI" + struct.pack("<II", *img.size) + img.tobytes("raw", "RGBA"))


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    keys, texts = gmd(UI / "buttonGuide_eng.gmd")
    sets = guide_sets()
    table = weapon_table()
    out_sets, dropped = {}, []
    for name, sid in SETS.items():
        lines = []
        for text, a, join, b, flags in sets[sid]:
            if text < 0:
                continue
            if a not in BUTTONS or (join and b not in BUTTONS):
                dropped.append(f"{name}: {keys[text]} {texts[text]!r} (button {a:#x} join {join} {b:#x})")
                continue
            ks = [a] + ([b] if join else [])
            lines.append({"text": texts[text], "key": keys[text], "join": "+" if join == 2 else "/",
                          "buttons": [{"pad": BUTTONS[k][0], "kbm": BUTTONS[k][1], "mod": BUTTONS[k][2]} for k in ks]})
        out_sets[name] = lines
    # the True Charged Slash charge: MHW's strong-charge set with its own name (GUIDE_TWO_47)
    out_sets["charge_true"] = [dict(l, text=texts[keys.index("GUIDE_TWO_47")]) if l["key"] == "GUIDE_TWO_46" else l
                               for l in out_sets["charge_strong"]]
    hold = texts[keys.index("GUIDE_HOLD")]
    # glyphs
    atlas = mhw_tex.read(FILES / "ui/common/tex/button_win_ID.tex").convert("RGBA")
    glyphs = {}
    for name, (r, c) in PAD.items():
        etdi(atlas.crop((c * 64, r * 64, c * 64 + 64, r * 64 + 64)), OUT / f"pad_{name}.etdi")
        glyphs[f"pad_{name}"] = f"pad_{name}.etdi"
    for name, (r, c) in KBM.items():
        y = 2048 + r * 64
        etdi(atlas.crop((c * 64, y, c * 64 + 64, y + 64)), OUT / f"kbm_{name}.etdi")
        glyphs[f"kbm_{name}"] = f"kbm_{name}.etdi"
    # effect sprites: white, alpha = luminance
    for name, idx in LIGHTS.items():
        im = mhw_tex.read(FILES / f"vfx/dds/cm/cm_light/cm_light_{idx:03d}_BM.tex").convert("RGBA")
        a = np.asarray(im).astype(np.float32)
        lum = a[..., :3].max(axis=2) * (a[..., 3] / 255.0)
        rgba = np.dstack([np.full(lum.shape, 255, np.uint8)] * 3 + [np.clip(lum, 0, 255).astype(np.uint8)])
        etdi(Image.fromarray(rgba, "RGBA"), OUT / f"fx_{name}.etdi")
    doc = {"source": "MHW buttonGuide.bgd / buttonGuideWp00.bgwd / buttonGuide_eng.gmd (tools/weapons/mhw_gs_hud.py)",
           "hold": hold, "sets": out_sets, "glyphs": glyphs, "mhw_sets": SETS,
           "weapon_table": {str(k): v for k, v in sorted(table.items()) if v}}
    (OUT / "guide.json").write_text(json.dumps(doc, indent=1))
    for name, lines in out_sets.items():
        print(f"{name:14s}", " | ".join(f"{l['text']} [{l['join'].join(b['pad'] + ('(' + b['mod'] + ')' if b['mod'] else '') for b in l['buttons'])}]" for l in lines))
    print("left out:", *dropped, sep="\n  ")
    print("->", OUT / "guide.json")


if __name__ == "__main__":
    main()
