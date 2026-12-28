"""Install exported Hollow Knight runtime worlds for the Boss Lab DLL.

The DLL runs each fight's original PlayMaker FSMs (src/hk) against the world
written by export_world.py. This copies the world, its decoded source audio and
the textures that can draw at runtime (tk2d atlases, particle materials and
non-baked sprites) into ignored mod/hollow_knight/<key>/world/, converted to the
overlay's raw ETDI format. Additive/screen materials also get an `_add.etdi`
variant (premultiplied colour, alpha = brightest channel) so the overlay's
alpha-blend pipeline reproduces their glow: src + dst * (1 - a). Multiply
materials get `_mul.etdi` (black, alpha = a * (1 - luminance)) for dst * src.
tk2d atlases get a `_mask.etdi` white silhouette for SpriteFlash hit flashes.

Run with Nightreign closed:
  tools/.venv/Scripts/python.exe tools/hollow_knight/install_world.py all
"""
import argparse
import json
import shutil
import struct
import sys
from pathlib import Path

import numpy as np
from PIL import Image

from build_arena import ROOT, stopped
from export_world import ENCOUNTERS

# Mirrors src/hk/hk_world.cpp BlendForShader and hk_render.cpp MarkBakedScenery.
ADDITIVE_KEYS = ("Additive", "LinearDodge", "Add", "Screen")
SCREEN_MASKS = ("white_scene_glow", "white_solid", "blanker white", "light solid", "statue death fader", "fader test", "init glow",
                "col_glow_remasker", "black_fader", "black_solid", "msk_generic", "vignette", "haze2", "gg_beam", "mainglow")
from extract_arena import ACTOR_NAMES as ACTORS


MAX_TEXTURE = 4096  # platform/d3d12_overlay.cpp RecordTextureUploads limit


def additive(shader):
    return bool(shader) and any(k in shader for k in ADDITIVE_KEYS)


def multiply(shader):
    return bool(shader) and not additive(shader) and "Multiply" in shader


def runtime_textures(world):
    """Texture ids the runtime can draw, those drawn additively or multiplied, and flash masks."""
    objects, materials, sprites = world["objects"], world["materials"], world["sprites"]
    scene = world.get("scene", "")
    used, glow, masks, mul = set(), set(), set(), set()

    def main_texture(material_id):
        m = materials.get(material_id) or {}
        t = (m.get("textures") or {}).get("_MainTex") or {}
        return t.get("texture"), m.get("shader")

    for collection in world["collections"].values():
        if not isinstance(collection, dict):
            continue
        for slot, texture in enumerate(collection.get("textures") or []):
            if not texture:
                continue
            used.add(texture)
            masks.add(texture)
            mats = collection.get("materials") or []
            if slot < len(mats) and additive((materials.get(mats[slot]) or {}).get("shader")):
                glow.add(texture)
            if slot < len(mats) and multiply((materials.get(mats[slot]) or {}).get("shader")):
                mul.add(texture)

    def actor(object_id):
        o = objects.get(object_id)
        while o is not None:
            if any(k in o["name"].lower() for k in ACTORS):
                return True
            o = objects.get(o.get("parent"))
        return False

    for object_id, o in objects.items():
        name = o["name"].lower()
        for c in o["components"]:
            kind = c.get("type")
            if kind in ("MeshRenderer", "SpriteRenderer", "ParticleSystemRenderer"):
                for material_id in c.get("materials") or []:
                    texture, shader = main_texture(material_id)
                    if additive(shader):
                        # tk2d MeshRenderers keep their collection texture; mark it glowing too.
                        for other in o["components"]:
                            if other.get("type") == "tk2dSprite":
                                col = world["collections"].get(((other.get("data") or {}).get("collection") or {}).get("asset"))
                                for t in (col or {}).get("textures") or []:
                                    if t:
                                        glow.add(t)
                    if kind == "ParticleSystemRenderer" and texture:
                        used.add(texture)
                        if additive(shader):
                            glow.add(texture)
                        if multiply(shader):
                            mul.add(texture)
            if kind == "SpriteRenderer" and isinstance(c.get("sprite"), str):
                sprite = sprites.get(c["sprite"]) or {}
                texture = sprite.get("texture")
                if not texture:
                    continue
                baked = not o.get("prefab") and (any(k in name for k in SCREEN_MASKS) or
                                                 (("Watcher" not in scene) and "gg_crowd" in name) or not actor(object_id))
                if not baked or o.get("prefab"):
                    used.add(texture)
                    mats = c.get("materials") or []
                    if mats and additive((materials.get(mats[0]) or {}).get("shader")):
                        glow.add(texture)
                    if mats and multiply((materials.get(mats[0]) or {}).get("shader")):
                        mul.add(texture)
    # tk2d atlases also get a white silhouette for SpriteFlash hit flashes.
    return used, glow & used, masks, mul & used


def write_etdi(path, rgba):
    h, w = rgba.shape[:2]
    path.write_bytes(b"ETDI" + struct.pack("<II", w, h) + np.ascontiguousarray(rgba, dtype=np.uint8).tobytes())


def glow_variant(rgba):
    """Premultiplied colour with alpha = brightest channel; see module docstring."""
    f = rgba.astype(np.float32) / 255
    premul = f[..., :3] * f[..., 3:4]
    peak = premul.max(axis=2, keepdims=True)
    colour = np.where(peak > 1e-4, premul / np.maximum(peak, 1e-4), 0)
    return (np.concatenate([colour, peak], axis=2) * 255 + .5).clip(0, 255).astype(np.uint8)


def multiply_variant(rgba):
    """Multiply (dst * src) as alpha blending: black at a * (1 - luminance)."""
    f = rgba.astype(np.float32) / 255
    luminance = f[..., :3] @ np.float32([.299, .587, .114])
    out = np.zeros_like(f)
    out[..., 3] = f[..., 3] * (1 - luminance)
    return (out * 255 + .5).clip(0, 255).astype(np.uint8)


def exported(key):
    """Export directory: Silksong encounters (silksong_<key>) live under extracted/silksong/<key>."""
    return ROOT / "extracted/silksong" / key.removeprefix("silksong_") if key.startswith("silksong_") else ROOT / "extracted/hollow_knight" / key


def install(key):
    source = exported(key) / "world"
    world_path = source / "world.json"
    if not world_path.exists():
        raise RuntimeError(f"{key}: run tools/hollow_knight/export_world.py {key} first")
    world = json.loads(world_path.read_text(encoding="utf-8"))
    used, glow, masks, mul = runtime_textures(world)
    target = ROOT / "mod/hollow_knight" / key / "world"
    staging = target.with_name("world.staging")
    if staging.exists():
        shutil.rmtree(staging)
    (staging / "textures").mkdir(parents=True)
    (staging / "audio").mkdir()
    size = 0
    for texture_id in sorted(used):
        entry = world["textures"].get(texture_id) or {}
        if not entry.get("file"):
            continue
        image = Image.open(source / entry["file"]).convert("RGBA")
        # The overlay uploads at most 4096 px per side (8192 atlases would be
        # 256 MB each); UVs are normalised, so a downscaled atlas still maps.
        if max(image.size) > MAX_TEXTURE:
            factor = MAX_TEXTURE / max(image.size)
            image = image.resize((max(1, round(image.width * factor)), max(1, round(image.height * factor))), Image.Resampling.LANCZOS)
        rgba = np.asarray(image)
        stem = Path(entry["file"]).stem
        write_etdi(staging / "textures" / f"{stem}.etdi", rgba)
        size += rgba.nbytes
        if texture_id in glow:
            write_etdi(staging / "textures" / f"{stem}_add.etdi", glow_variant(rgba))
            size += rgba.nbytes
        if texture_id in mul:
            write_etdi(staging / "textures" / f"{stem}_mul.etdi", multiply_variant(rgba))
            size += rgba.nbytes
        if texture_id in masks:
            mask = rgba.copy()
            mask[..., :3] = 255
            write_etdi(staging / "textures" / f"{stem}_mask.etdi", mask)
            size += rgba.nbytes
    clips = 0
    for clip in world["audio"].values():
        if clip.get("file") and (source / clip["file"]).exists():
            shutil.copy2(source / clip["file"], staging / clip["file"])
            clips += 1
    shutil.copy2(world_path, staging / "world.json")
    # Foreground scenery (extract_arena.py front.png): drawn over the runtime sprites.
    front = exported(key) / "front.png"
    if front.exists():
        image = Image.open(front).convert("RGBA")
        if max(image.size) > MAX_TEXTURE:
            factor = MAX_TEXTURE / max(image.size)
            image = image.resize((round(image.width * factor), round(image.height * factor)), Image.Resampling.LANCZOS)
        write_etdi(staging / "front.etdi", np.asarray(image))
    if target.exists():
        shutil.rmtree(target)
    staging.rename(target)
    print(f"{key}: {len(used)} runtime textures ({size / 1e6:.0f} MB), {clips} audio clips -> {target}", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("key", help="Hollow Knight key, silksong_<key>, or all (Hollow Knight)")
    args = parser.parse_args()
    stopped()
    for key in sorted(ENCOUNTERS) if args.key == "all" else [args.key]:
        install(key)


if __name__ == "__main__":
    sys.exit(main())
