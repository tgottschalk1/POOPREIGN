"""Render staged weapon meshes mounted on c0000, drawn idle and first impact."""
import json
import sys

import numpy as np
from PIL import Image, ImageDraw

import mhw_weapon_moveset as compiler
import mhw_hunter as hunter
import weapon_mhw


def render(key):
    doc = json.loads((compiler.ROOT / f"data/weapons/mhw_{key}.json").read_text(encoding="utf8"))
    w = doc["weapon"]
    rt = weapon_mhw.retarget(f'wp{doc["wp"]:02d}')
    scale = 52 if key in {"ig", "lance", "hh"} else 64
    meshes = []
    for side, suffix in [("R", ""), ("L", "left")][:2 if w.get("paired_style") else 1]:
        path = compiler.ROOT / "extracted/mhw/weapons" / f'wp_a_{w["model"]}' / suffix
        model = json.loads((path / "model.json").read_text())
        for mesh in model["meshes"]:
            meshes.append((side, np.array(mesh["positions"]), np.array(mesh["triangles"])))
    image = Image.new("RGB", (960, 640), "#192231")
    draw = ImageDraw.Draw(image)
    attack = next(iter(doc["attacks"]))
    for col, role in enumerate(["idle_drawn", attack]):
        clip = doc["motions"][role]
        frames, _, _ = hunter.convert(rt, clip["bank"], clip["motion"], 0, clip.get("from", 0))
        k = round(sum(doc["attacks"][role][0])/4) if col else 0
        pose = hunter.worlds(rt.dst, [hunter.mat(*x) for x in frames[k]])
        for row, axis in enumerate([0, 2]):
            def view(p):
                return np.array([240 + 480*col, 234 + row*320]) + p[..., [axis, 1]] * [scale, -scale]
            draw.line([tuple(view(np.array([x,0,x]))) for x in [-3.6,3.6]],fill="#637285")
            for name in hunter.MAP.values():
                if name not in rt.dst_index or "Finger" in name:
                    continue
                i = rt.dst_index[name]
                a, b = pose[i][:3,3], pose[rt.dst[i]["parent"]][:3,3]
                draw.line([tuple(view(a)),tuple(view(b))], fill="#9daec8", width=4)
            for side, pos, faces in meshes:
                m = pose[rt.dst_index[side + "_Weapon"]]
                verts = pos @ rt.MOUNT.T @ m[:3,:3].T + m[:3,3]
                tri = verts[faces]
                normal = np.cross(tri[:,1]-tri[:,0],tri[:,2]-tri[:,0])
                light = abs(normal @ [.27,.8,.52]) / np.maximum(np.linalg.norm(normal,axis=1),1e-9)
                color = np.array([95,204,255] if side == "R" else [255,193,90])
                points = view(verts)
                for j in np.argsort(tri[:,:,2-axis].mean(axis=1)):
                    draw.polygon([tuple(p) for p in points[faces[j]]],fill=tuple((color*(.5+.5*light[j])).astype(int)))
                x,y = view(m[:3,3])
                draw.ellipse((x-3,y-3,x+3,y+3),outline="white")
            draw.text((12+480*col,9+320*row),f'{w["name"]}   {role}   {["front","side"][row]}   {scale} px/m')
    image.save(compiler.ROOT / "logs" / f"mhw_melee_{key}.png")


if __name__ == "__main__":
    for key in sys.argv[1:]:
        render(key)
