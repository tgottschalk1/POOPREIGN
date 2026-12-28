"""Minecraft's trident (the held and thrown 3D model, not the flat item picture) as a Nightreign weapon part.

    tools/.venv/Scripts/python.exe tools/weapons/block/trident.py [--preview] [--parts]
Boxes as the game's trident model has them, 1 pixel = 1/16 m, tips at y = -4, butt at y = 27; texture from the owner's own install.
Author frame of tools/weapons/block/models.py: z forward to the tips, y up, hand at the origin."""
import io, json, sys, zipfile
import numpy as np
from PIL import Image
import models as M
KEY, NUMBER, HAND_Y, PX = "mc_trident", 9183, 17., 1/16
#        x     y    z    w  h   d  u  v  mirrored
BOXES = [(-.5,  2., -.5, 1, 25, 1, 0, 6, False),      # shaft
         (-1.5, 0., -.5, 3, 2,  1, 4, 0, False),      # cross piece
         (-2.5, -3., -.5, 1, 4, 1, 4, 3, False),      # outer prongs, middle prong
         (1.5, -3., -.5, 1, 4,  1, 4, 3, True),
         (-.5, -4., -.5, 1, 4,  1, 0, 0, False)]


def build(tw, th):
    g = {k: [] for k in ("positions", "normals", "tangents", "uvs", "triangles")}
    to = lambda p: np.array((p[0]*PX, p[2]*PX, (HAND_Y-p[1])*PX))           # model (x, y down the shaft, z) -> author; determinant +1
    for x, y, z, w, h, d, u, v, mir in BOXES:
        X, Y, Z = x+w, y+h, z+d
        faces = [((0, 0, -1), [(x, y, z), (X, y, z), (X, Y, z), (x, Y, z)], (u+d, v+d, w, h)), ((0, 0, 1), [(X, y, Z), (x, y, Z), (x, Y, Z), (X, Y, Z)], (u+2*d+w, v+d, w, h)),
                 ((-1, 0, 0), [(x, y, Z), (x, y, z), (x, Y, z), (x, Y, Z)], (u, v+d, d, h)), ((1, 0, 0), [(X, y, z), (X, y, Z), (X, Y, Z), (X, Y, z)], (u+d+w, v+d, d, h)),
                 ((0, -1, 0), [(x, y, Z), (X, y, Z), (X, y, z), (x, y, z)], (u+d, v, w, d)), ((0, 1, 0), [(x, Y, z), (X, Y, z), (X, Y, Z), (x, Y, Z)], (u+d+w, v, w, d))]
        for n, c, (fu, fv, fw, fh) in faces:
            e = .06; uv = [(fu+e, fv+e), (fu+fw-e, fv+e), (fu+fw-e, fv+fh-e), (fu+e, fv+fh-e)]
            if mir: uv = [uv[1], uv[0], uv[3], uv[2]]
            q = [to(p) for p in c]; nn = to(np.array(n)+(0, HAND_Y, 0)); nn = nn/np.linalg.norm(nn)
            if np.dot(np.cross(q[1]-q[0], q[2]-q[0]), nn) < 0: q, uv = q[::-1], uv[::-1]
            b = len(g["positions"]); t = (q[1]-q[0])/np.linalg.norm(q[1]-q[0])
            for p, (a, r) in zip(q, uv): g["positions"].append(p); g["normals"].append(nn); g["tangents"].append((*t, 1.)); g["uvs"].append((a/tw, r/th))
            g["triangles"] += [(b, b+1, b+2), (b, b+2, b+3)]
    return {k: np.array(v) for k, v in g.items()}


def main():
    with zipfile.ZipFile(M.ENV.jar) as z: img = Image.open(io.BytesIO(z.read("assets/minecraft/textures/entity/trident/trident.png"))).convert("RGBA")
    g = build(*img.size); a = np.array(img); a[a[..., 3] < 128] = a[a[..., 3] >= 128].mean(0)
    tex = {"a": Image.fromarray(a[..., :3]).resize((512, 512*img.height//img.width), Image.NEAREST), "n": M.NORMAL, "m": Image.new("L", (64, 64), 130), "e": M.SHIMMER}
    for r, im in tex.items():
        if im is not None: im.save(M.OUT/"textures"/f"{KEY}_{r}.png")
    d = M.OUT/KEY; d.mkdir(exist_ok=True); np.savez_compressed(d/"mesh.npz", **{f"{KEY}.{k}": v for k, v in g.items()}); p = g["positions"]
    (d/"points.json").write_text(json.dumps({"points": {"muzzle": (0, 0, float(p[:, 2].max())), "butt": (0, 0, float(p[:, 2].min()))}}))
    print("texture", img.size, len(g["triangles"]), "triangles", p.min(0).round(3), p.max(0).round(3))
    # the flying one, drawn by lab::mc_fx::Posed: x forward, y up, z right
    sys.path.insert(0, str(M.ROOT/"tools/minecraft")); from mc_particles import etdi, OUT as FX
    q = [[[*np.round(p[i][[2, 1, 0]], 5).tolist(), *np.round(g["uvs"][i], 5).tolist()] for i in range(b, b+4)] for b in range(0, len(p), 4)]
    (FX/"model_trident.etdi").write_bytes(etdi(img)); (FX/"models/trident.json").write_text(json.dumps({"texture": "model_trident", "quads": q})); print(len(q), "quads for the flight")
    if "--preview" in sys.argv:
        from preview import render, sheet_of
        sheet_of([render({KEY: g}, {KEY: tex}, (900, 300), yaw=y, pitch=q) for y, q in ((-90, 80), (-60, 20))]).save(M.OUT/"trident.png")
    if "--parts" in sys.argv:
        import convert; convert.OUT = M.OUT; convert.convert(KEY, NUMBER, True)
        for s in ("", "_l"): M.shimmer(M.OUT/f"wp_a_{NUMBER}{s}.partsbnd.dcx")


if __name__ == "__main__": main()
