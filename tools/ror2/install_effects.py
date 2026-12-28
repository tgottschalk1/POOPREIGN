"""Install exported RoR2 effect worlds (tools/ror2/export_effects.py) for the
Boss Lab DLL: copies world.json and converts every texture to the overlay's raw
ETDI format (b"ETDI" + u32 width + u32 height + RGBA8) into the ignored
mod/ror2fx/<key>/. The DLL simulates the effects with the shared Unity runtime
(src/hk) and draws them with Hopoo's Cloud Remap shader (world pass).

Run with Nightreign closed:
    tools/.venv/Scripts/python.exe tools/ror2/install_effects.py lemurian [...]
"""
import argparse
import shutil
import struct
import subprocess
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[2]
MAX_TEXTURE = 4096


def game_running():
    out = subprocess.run(["tasklist", "/FI", "IMAGENAME eq nightreign.exe"], capture_output=True, text=True).stdout
    return "nightreign.exe" in out.lower()


def write_etdi(src, dst):
    im = Image.open(src).convert("RGBA")
    if max(im.size) > MAX_TEXTURE:
        im.thumbnail((MAX_TEXTURE, MAX_TEXTURE))
    px = np.asarray(im, np.uint8)
    dst.write_bytes(b"ETDI" + struct.pack("<II", im.width, im.height) + px.tobytes())


def install(key):
    src = ROOT / "extracted/ror2" / key / "effects"
    if not (src / "world.json").exists():
        raise SystemExit(f"{key}: run tools/ror2/export_effects.py {key} first")
    dst = ROOT / "mod/ror2fx" / key
    if dst.exists():
        shutil.rmtree(dst)
    (dst / "textures").mkdir(parents=True)
    shutil.copy2(src / "world.json", dst / "world.json")
    count = 0
    for png in sorted((src / "textures").glob("*.png")):
        write_etdi(png, dst / "textures" / (png.stem + ".etdi"))
        count += 1
    # radial falloff for the effect lights' floor glow / halo (lab/ror2_fx), premultiplied-style white
    n = 64
    yy, xx = np.mgrid[0:n, 0:n]
    r = np.clip(1.0 - np.hypot(xx - (n - 1) / 2, yy - (n - 1) / 2) / (n / 2), 0, 1) ** 2
    rgba = np.dstack([np.full((n, n), 255, np.uint8)] * 3 + [(r * 255).astype(np.uint8)])
    (dst / "textures").mkdir(parents=True, exist_ok=True)
    (dst / "textures" / "_glow.etdi").write_bytes(b"ETDI" + struct.pack("<II", n, n) + rgba.tobytes())
    print(f"{key}: installed world + {count} textures -> {dst}")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("keys", nargs="+")
    args = ap.parse_args()
    if game_running():
        raise SystemExit("nightreign.exe is running: install with the game closed")
    for key in args.keys:
        install(key)


if __name__ == "__main__":
    main()
