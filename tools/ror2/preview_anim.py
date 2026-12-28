"""preview_anim.py <key> <anim id> [frames...]: skin extracted/ror2/<key>/model.json with the *encoded* Havok clip
(decoded by tools/convert/hk_spline.py) and draw side views of several frames -> anim_<id>.png. Validates the
Unity -> Nightreign bone space, bind pose and spline encoding together, without the game."""
import json, sys
from pathlib import Path
import numpy as np
from PIL import Image, ImageDraw
sys.path.insert(0, "tools/convert"); sys.path.insert(0, "tools/ror2")
from hk_spline import decode_clip
import ror2_unity as u

key, anim = sys.argv[1], int(sys.argv[2])
d = Path("extracted/ror2") / key
m = json.loads((d / "model.json").read_text())
sk = json.loads((d / "skeleton.json").read_text())["bones"]
clip = json.loads((d / "clips" / f"{anim}.json").read_text())
n = clip["spline"]["numFrames"]
frames = [int(f) for f in sys.argv[3:]] or [0, n // 4, n // 2, 3 * n // 4, n - 1]
bind = []
for node in m["nodes"]:
    local = u.trs(node["t"], node["q"], node["s"])
    bind.append(local if node["parent"] < 0 else bind[node["parent"]] @ local)
inv_bind = [np.linalg.inv(b) for b in bind]
P = np.concatenate([np.array(me["positions"]) for me in m["meshes"]])
BI = np.concatenate([np.array(me["bone_indices"]) for me in m["meshes"]])
BW = np.concatenate([np.array(me["bone_weights"]) for me in m["meshes"]])
size = 300
import os
SC = float(os.environ.get("PREVIEW_SCALE", "50"))
canvas = Image.new("RGB", (size * len(frames), size * 2), (30, 30, 36))
dr = ImageDraw.Draw(canvas)
for col, f in enumerate(frames):
    dec = decode_clip(clip, f)
    world = []
    for i, b in enumerate(sk):
        t, q, s = dec[i]
        local = u.trs(t, q, s)
        world.append(local if b["parent"] < 0 else world[b["parent"]] @ local)
    skin = [world[i] @ inv_bind[i] for i in range(len(sk))]
    V = np.zeros((len(P), 3))
    Ph = np.c_[P, np.ones(len(P))]
    for k in range(4):
        M = np.stack([skin[i] for i in BI[:, k]])
        V += BW[:, k:k + 1] * np.einsum("nij,nj->ni", M, Ph)[:, :3]
    rm = clip.get("root_motion", {}).get("samples")
    for (x, y, z) in V:
        dr.point((col * size + size / 2 + z * SC, size / 2 - y * SC), fill=(200, 180, 220))   # side (forward = left)
        dr.point((col * size + size / 2 + x * SC, 2 * size - size / 2 - y * SC), fill=(180, 220, 200))  # front
    dr.text((col * size + 5, 5), f"f{f}", fill=(255, 255, 0))
canvas.save(d / f"anim_{anim}.png")
print("ok", n, "frames")
