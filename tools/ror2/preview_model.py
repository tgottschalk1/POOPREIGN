"""preview_model.py <key>: front/side point renders of extracted/ror2/<key>/model.json coloured by the albedo texture
at each vertex UV (checks orientation, scale, UV and texture conversion without the game). Writes preview.png."""
import json, struct, sys
from pathlib import Path
import numpy as np
from PIL import Image, ImageDraw
import texture2ddecoder

key = sys.argv[1]
d = Path("extracted/ror2") / key
m = json.loads((d / "model.json").read_text())

def load_dds(path):
    raw = path.read_bytes()
    h, w = struct.unpack_from("<II", raw, 12)
    dxgi = struct.unpack_from("<I", raw, 128)[0]
    data = raw[148:]
    n = max(1, (w + 3) // 4) * max(1, (h + 3) // 4) * 16
    n = n // 2 if dxgi in (71, 72) else n
    rgba = {71: texture2ddecoder.decode_bc1, 72: texture2ddecoder.decode_bc1, 98: texture2ddecoder.decode_bc7, 99: texture2ddecoder.decode_bc7}[dxgi](data[:n], w, h)
    return Image.frombytes("RGBA", (w, h), rgba, "raw", "BGRA")

tex = {}
size = 512
canvas = Image.new("RGB", (size * 2, size), (40, 40, 48))
dr = ImageDraw.Draw(canvas)
allp = np.concatenate([np.array(me["positions"]) for me in m["meshes"]])
lo, hi = allp.min(0), allp.max(0)
scale = (size - 40) / max(hi - lo)
for me in m["meshes"]:
    mat = m["materials"][me["material"]]
    if mat["albedo"] and mat["albedo"] not in tex:
        tex[mat["albedo"]] = load_dds(d / "textures" / f"{mat['albedo']}.dds").convert("RGB")
    img = tex.get(mat["albedo"])
    P = np.array(me["positions"])
    for (x, y, z), (uu, vv) in zip(P, me["uvs"]):
        c = img.getpixel((int(uu % 1 * (img.width - 1)), int(vv % 1 * (img.height - 1)))) if img else (200, 200, 200)
        fx = 20 + (x - lo[0]) * scale; fy = size - 20 - (y - lo[1]) * scale      # front view (looking along +Z at a -Z facing model)
        sx = size + 20 + (z - lo[2]) * scale                                        # side view: -Z (forward) to the left
        dr.point((fx, fy), fill=c); dr.point((sx, fy), fill=c)
canvas.save(d / "preview.png")
print(f"bounds min {lo.round(2)} max {hi.round(2)} (Nightreign model space, metres)")
