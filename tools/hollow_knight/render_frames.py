"""Render HkSim draw-list dumps (--frames DIR) to PNGs for offline visual review.

Each frame_NNNN.json holds the runtime's draw list in source units. Meshes are
rasterised triangle by triangle with their exported textures over the arena's
baked scenery, using the same alpha / glow approximations as the DLL overlay.

  build/RelWithDebInfo/HkSim.exe extracted/hollow_knight/<key>/world/world.json --seconds 30 \
      --frames extracted/hollow_knight/<key>/frames --frame-every 2
  tools/.venv/Scripts/python.exe tools/hollow_knight/render_frames.py <key> [--sheet]
"""
import argparse
import json
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[2]
W, H = 960, 540
ADDITIVE = 1  # hk::Blend: Alpha 0, Additive 1, Premultiplied 2, Multiply 3, Screen 4


def load_texture(cache, world_dir, world, tex_id):
    if tex_id not in cache:
        entry = world["textures"].get(tex_id) or {}
        path = world_dir / entry["file"] if entry.get("file") else None
        cache[tex_id] = np.asarray(Image.open(path).convert("RGBA"), dtype=np.float32) / 255 if path and path.exists() else None
    return cache[tex_id]


def draw_triangle(canvas, tex, pts, uvs, color, glow, multiply=False):
    """Affine-map one textured triangle into the float RGB canvas."""
    xs, ys = pts[:, 0], pts[:, 1]
    x0, x1 = int(max(np.floor(xs.min()), 0)), int(min(np.ceil(xs.max()), W))
    y0, y1 = int(max(np.floor(ys.min()), 0)), int(min(np.ceil(ys.max()), H))
    if x1 <= x0 or y1 <= y0:
        return
    gy, gx = np.mgrid[y0:y1, x0:x1].astype(np.float32) + .5
    a, b, c = pts
    den = (b[1] - c[1]) * (a[0] - c[0]) + (c[0] - b[0]) * (a[1] - c[1])
    if abs(den) < 1e-6:
        return
    l1 = ((b[1] - c[1]) * (gx - c[0]) + (c[0] - b[0]) * (gy - c[1])) / den
    l2 = ((c[1] - a[1]) * (gx - c[0]) + (a[0] - c[0]) * (gy - c[1])) / den
    l3 = 1 - l1 - l2
    inside = (l1 >= 0) & (l2 >= 0) & (l3 >= 0)
    if not inside.any():
        return
    u = l1 * uvs[0, 0] + l2 * uvs[1, 0] + l3 * uvs[2, 0]
    v = l1 * uvs[0, 1] + l2 * uvs[1, 1] + l3 * uvs[2, 1]
    if tex is None:
        rgba = np.ones(u.shape + (4,), np.float32)
    else:
        th, tw = tex.shape[:2]
        tx = np.clip((u * tw).astype(int), 0, tw - 1)
        ty = np.clip((v * th).astype(int), 0, th - 1)
        rgba = tex[ty, tx]
    rgba = rgba * np.asarray(color, np.float32)
    alpha = rgba[..., 3:4] * inside[..., None]
    region = canvas[y0:y1, x0:x1]
    if glow:
        region += rgba[..., :3] * alpha
    elif multiply:  # the overlay's approximation: black at a * (1 - luminance)
        luminance = rgba[..., :3] @ np.float32([.299, .587, .114])
        region[:] = region * (1 - alpha * (1 - luminance[..., None]))
    else:
        region[:] = rgba[..., :3] * alpha + region * (1 - alpha)


def render(key, frames_dir, out_dir):
    world_dir = ROOT / "extracted/hollow_knight" / key / "world"
    world = json.loads((world_dir / "world.json").read_text(encoding="utf-8"))
    arena = json.loads((ROOT / "data/arenas" / f"hollow_knight_{key}.json").read_text())
    scene = json.loads((ROOT / "extracted/hollow_knight" / key / "scene.json").read_text())
    lo, bottom, hi, top = scene["bounds"]
    backdrop = np.asarray(Image.open(ROOT / "extracted/hollow_knight" / key / "arena.png").convert("RGB").resize((W, H)), np.float32) / 255
    front_path = ROOT / "extracted/hollow_knight" / key / "front.png"
    front = np.asarray(Image.open(front_path).convert("RGBA").resize((W, H)), np.float32) / 255 if front_path.exists() and not scene.get("foreground_native") else None
    # The bake spans `bounds`; map source units onto the same pixels, with the
    # 38.1-unit perspective the DLL bridge applies around the bake camera.
    sx, sy = W / (hi - lo), H / (top - bottom)
    vb = arena["visual_bounds"]
    cam_x, cam_y = arena["source_center_x"], arena["source_floor_y"] + (vb[1] + vb[3]) * .5 / arena["source_world_scale"]
    cache, outputs = {}, []
    out_dir.mkdir(parents=True, exist_ok=True)
    for frame_path in sorted(frames_dir.glob("frame_*.json")):
        frame = json.loads(frame_path.read_text())
        canvas = backdrop.copy()
        for mesh in frame["meshes"]:
            pos = np.asarray(mesh["pos"], np.float32)
            if pos.size == 0:
                continue
            z = pos[:, 2] if pos.shape[1] > 2 else np.zeros(len(pos), np.float32)
            if mesh["blend"] == 3 and z.mean() > 5:  # DLL: background multiply haze is hidden by scenery
                continue
            k = np.where(38.1 + z > .1, 38.1 / np.maximum(38.1 + z, .1), 1)
            px, py = cam_x + (pos[:, 0] - cam_x) * k, cam_y + (pos[:, 1] - cam_y) * k
            pts = np.stack([(px - lo) * sx, (top - py) * sy], axis=1)
            uvs = np.asarray(mesh["uv"], np.float32)
            idx = mesh["idx"]
            tex = load_texture(cache, world_dir, world, mesh["tex"]) if mesh["tex"] else None
            glow = mesh["blend"] in (ADDITIVE, 4)
            for t in range(0, min(len(idx), 6000), 3):
                tri = idx[t:t + 3]
                if len(tri) == 3 and max(tri) < len(pts):
                    draw_triangle(canvas, tex, pts[tri], uvs[tri], mesh["color"], glow, mesh["blend"] == 3)
        if front is not None:  # foreground scenery over the runtime sprites, as in the DLL
            canvas = front[..., :3] * front[..., 3:] + canvas * (1 - front[..., 3:])
        image = Image.fromarray((np.clip(canvas, 0, 1) * 255).astype(np.uint8))
        hero = frame.get("hero")
        if hero:
            # Nightreign-sized hero hurtbox: 1.6 x 4 source units from the feet (transform - 0.58).
            hx = (hero[0] - lo) * sx
            ImageDraw.Draw(image).rectangle([hx - .8 * sx, (top - hero[1] - 3.42) * sy, hx + .8 * sx, (top - hero[1] + .58) * sy], outline=(0, 255, 120))
        ImageDraw.Draw(image).text((6, 6), f"{key} t={frame['t']:.1f}s", fill=(255, 255, 0))
        path = out_dir / (frame_path.stem + ".png")
        image.save(path)
        outputs.append(path)
    return outputs


def sheet(paths, target):
    cols = 3
    tiles = [Image.open(p).resize((W // 2, H // 2)) for p in paths]
    rows = (len(tiles) + cols - 1) // cols
    out = Image.new("RGB", (cols * W // 2, rows * H // 2))
    for i, t in enumerate(tiles):
        out.paste(t, ((i % cols) * W // 2, (i // cols) * H // 2))
    out.save(target)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("key")
    parser.add_argument("--frames", type=Path)
    parser.add_argument("--sheet", type=Path)
    args = parser.parse_args()
    frames = args.frames or ROOT / "extracted/hollow_knight" / args.key / "frames"
    paths = render(args.key, frames, frames / "png")
    print(f"{len(paths)} frames -> {frames / 'png'}")
    if args.sheet and paths:
        sheet(paths, args.sheet)


if __name__ == "__main__":
    main()
