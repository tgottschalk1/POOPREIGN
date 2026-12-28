"""Build Boss Lab's native Nightreign boss-gauge artwork from the owner's install.

    tools/.venv/Scripts/python.exe tools/lab/build_boss_hud.py [--install] [--refresh]

Source files and all staged outputs stay in ignored extracted/nightreign/boss_hud.
--install copies the four generated ETDI textures and native font to mod/menu/bosslab, and
refuses while nightreign.exe runs. NR_GAME_DIR and NRTOOL_PATH override the usual
local install/tool locations. No original game file is modified.

Source evidence: /menu/01_000_fe.gfx, BossList -> first Item -> HP. Its background
sprite 397 uses MENU_FE_GaugeBG_00, Current/327 uses MENU_FE_Gauge_03, Delay/321
uses MENU_FE_Gauge_04, and the moving right cap/323 uses MENU_FE_Gauge_00. The
art is resolved by those names in the original texture-atlas XML, not by fixed
crop coordinates. At the original 1920x1080 canvas the bar is 1000x11 at (461,
855); its name uses MenuFont_01, 24px, #cccccc. The original DefineFont3 glyphs
from /font/eu_std/font.gfx become font_boss.ttf without substituting a typeface.
"""

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import struct
import subprocess
import xml.etree.ElementTree as ET

from PIL import Image

from gfx_font import convert_font

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "extracted/nightreign/boss_hud"
INSTALL = ROOT / "mod/menu/bosslab"
TOOL = Path(os.environ.get("NRTOOL_PATH", ROOT / "tools/NrTool/bin/out/NrTool.exe"))
SOURCE_PATHS = ("/menu/01_common_h.tpf.dcx", "/menu/01_common_h.sblytbnd.dcx", "/font/eu_std/font.gfx")
SPRITES = {
    "boss_bg": "MENU_FE_GaugeBG_00.png",
    "boss_hp": "MENU_FE_Gauge_03.png",
    "boss_damage": "MENU_FE_Gauge_04.png",
    "boss_cap": "MENU_FE_Gauge_00.png",
}
OUTPUT_FILES = tuple(f"{stem}.etdi" for stem in SPRITES) + ("font_boss.ttf",)


def require_game_closed():
    result = subprocess.run(
        ["tasklist", "/FI", "IMAGENAME eq nightreign.exe", "/FO", "CSV", "/NH"],
        check=True, capture_output=True, encoding="utf-8", errors="replace",
    )
    if re.search(r'^"nightreign\.exe"', result.stdout, re.I | re.M):
        raise RuntimeError("nightreign.exe is running; close the game before installing boss HUD textures")


def nrtool(*args):
    if not TOOL.is_file():
        raise FileNotFoundError(f"NrTool missing: {TOOL}; build tools/NrTool first")
    result = subprocess.run(
        [str(TOOL), *map(str, args)], cwd=ROOT,
        env={**os.environ, "MSYS_NO_PATHCONV": "1", "PYTHONIOENCODING": "utf-8"},
        capture_output=True, encoding="utf-8", errors="replace",
    )
    if result.returncode:
        raise RuntimeError(f"NrTool {args[0]} failed:\n{(result.stdout + result.stderr)[-2000:]}")


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def build(refresh=False):
    source = OUT / "source"
    dds = OUT / "dds"
    for path in SOURCE_PATHS:
        local = source / Path(path).name
        unpacked = source / (Path(path).name + ".unpacked")
        if refresh or not local.is_file() or ("sblytbnd" in path and not unpacked.is_dir()):
            nrtool("extract", path, source)
    if refresh or not (dds / "SB_FE_0.dds").is_file():
        nrtool("bb-tpf", dds, source / "01_common_h.tpf.dcx")

    layouts = source / "01_common_h.sblytbnd.dcx.unpacked"
    entries = {}
    for layout in layouts.glob("*.layout"):
        atlas = ET.parse(layout).getroot()
        atlas_name = atlas.attrib["imagePath"].replace("\\", "/").rsplit("/", 1)[-1]
        for sub in atlas.findall("SubTexture"):
            if sub.attrib["name"] not in SPRITES.values():
                continue
            if sub.attrib["name"] in entries:
                raise ValueError(f"Ambiguous native HUD sprite: {sub.attrib['name']}")
            entries[sub.attrib["name"]] = (layout, Path(atlas_name).stem, sub.attrib)

    manifest = {
        "source_files": {p: sha(source / Path(p).name) for p in SOURCE_PATHS},
        "source_evidence": "/menu/01_000_fe.gfx BossList/Item_0_0/HP",
        "canvas": [1920, 1080], "bar": {"position": [461, 855], "size": [1000, 11]},
        "sprites": {},
    }
    for stem, name in SPRITES.items():
        if name not in entries:
            raise ValueError(f"Native HUD sprite missing from atlas layouts: {name}")
        layout, atlas_name, attr = entries[name]
        x, y, w, h = (int(attr[k]) for k in ("x", "y", "width", "height"))
        if attr.get("half", "0") != "0" or min(x, y) < 0 or min(w, h) <= 0:
            raise ValueError(f"Unsupported native atlas rectangle: {name}: {attr}")
        with Image.open(dds / f"{atlas_name}.dds") as atlas:
            if x + w > atlas.width or y + h > atlas.height:
                raise ValueError(f"Native HUD crop exceeds its atlas: {name}")
            crop = atlas.crop((x, y, x + w, y + h)).convert("RGBA")
        target = OUT / f"{stem}.etdi"
        target.write_bytes(b"ETDI" + struct.pack("<II", w, h) + crop.tobytes("raw", "RGBA"))
        # The staging preview is intentionally not installed.
        crop.save(OUT / f"{stem}.png")
        manifest["sprites"][stem] = {
            "sprite": name, "atlas": atlas_name, "layout": layout.name,
            "rect": [x, y, w, h], "sha256": sha(target),
        }
        raw = target.read_bytes()
        if raw[:4] != b"ETDI" or len(raw) != 12 + w * h * 4:
            raise ValueError(f"ETDI readback failed: {target}")
    manifest["font"] = convert_font(source / "font.gfx", OUT / "font_boss.ttf")
    manifest["font"]["sha256"] = sha(OUT / "font_boss.ttf")
    (OUT / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return manifest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--install", action="store_true", help="copy the four textures and native font into mod/menu/bosslab")
    parser.add_argument("--refresh", action="store_true", help="read current original archive files again")
    args = parser.parse_args()
    if args.install:
        require_game_closed()
    manifest = build(args.refresh)
    if args.install:
        require_game_closed()
        INSTALL.mkdir(parents=True, exist_ok=True)
        for name in OUTPUT_FILES:
            require_game_closed()
            shutil.copy2(OUT / name, INSTALL / name)
        print(f"Installed {len(SPRITES)} native boss-gauge textures and native font to {INSTALL}")
    else:
        print(f"Staged {len(SPRITES)} native boss-gauge textures and native font in {OUT}")
    for stem, info in manifest["sprites"].items():
        print(f"  {stem}: {info['sprite']} {info['rect'][2]}x{info['rect'][3]}")
    print(f"  font_boss.ttf: {manifest['font']['source_name']}, {manifest['font']['glyphs']} original glyphs")


if __name__ == "__main__":
    main()
