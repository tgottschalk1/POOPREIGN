"""Contact sheet of a converted character in its own clips (reads the finished intermediate, so it checks the conversion).
    lotf_preview.py <key> <out.png> Clip:seconds ..."""
import json, sys
import numpy as np
from PIL import Image, ImageDraw
sys.path.insert(0, str(__import__("pathlib").Path(__file__).parent)); from lotf_extract import OUT, ROOT, world
sys.path.insert(0, str(ROOT / "tools/convert")); from hk_spline import decode_clip
key, dest, want = sys.argv[1], sys.argv[2], sys.argv[3:]; d = OUT / key
M = json.loads((d / "model.json").read_text()); B = json.loads((d / "skeleton.json").read_text())["bones"]; C = {v["name"]: k for k, v in json.loads((d / "clips.json").read_text()).items()}
par = [b["parent"] for b in B]; bind = world(par, *[np.array([b[k][:n] for b in B], float) for k, n in (("t", 3), ("r", 4), ("s", 3))])
def dds(p):
    """Pillow does not know the sRGB variants of BC1 / BC3: read them as their plain ones (same bits)"""
    import io, struct
    b = bytearray(p.read_bytes())
    if b[84:88] == b"DX10": struct.pack_into("<I", b, 128, {72: 71, 78: 77}.get(struct.unpack_from("<I", b, 128)[0], struct.unpack_from("<I", b, 128)[0]))
    return Image.open(io.BytesIO(bytes(b))).convert("RGB")
def mat(t, q, s):
    x, y, z, w = np.moveaxis(q, -1, 0); R = np.stack([np.stack([1-2*(y*y+z*z), 2*(x*y-z*w), 2*(x*z+y*w)], -1), np.stack([2*(x*y+z*w), 1-2*(x*x+z*z), 2*(y*z-x*w)], -1), np.stack([2*(x*z-y*w), 2*(y*z+x*w), 1-2*(x*x+y*y)], -1)], -2)
    m = np.zeros((len(t), 4, 4)); m[:, :3, :3] = R * s[:, None, :]; m[:, :3, 3] = t; m[:, 3, 3] = 1; return m
inv = np.linalg.inv(mat(*bind)); W, H = 420, 420; tiles = []; rng = np.random.default_rng(1)
for spec in want:
    n, t = spec.split(":"); clip = json.loads((d / "clips" / f"{C[n]}.json").read_text()); nf = clip["spline"]["numFrames"]
    f = decode_clip(clip, min(nf - 1, int(float(t) * 30))); f = [f[i] for i in range(len(f))]; T, Q, S_ = (np.array([x[k] for x in f], float) for k in range(3)); m = mat(*world(par, T, Q, S_)) @ inv
    img = np.full((H, W, 3), 45, np.uint8); zb = np.full((H, W), 1e9)
    for me in M["meshes"]:
        p, bi, bw, uv, tri = (np.array(me[k]) for k in ("positions", "bone_indices", "bone_weights", "uvs", "triangles")); h = np.c_[p, np.ones(len(p))]
        q = np.einsum("vb,vbij,vj->vi", bw, m[bi], h)[:, :3]; tx = dds(d / "textures" / (M["materials"][me["material"]]["albedo"] + ".dds")); tx.thumbnail((512, 512)); tx = np.asarray(tx)
        a, b_, c = q[tri[:, 0]], q[tri[:, 1]], q[tri[:, 2]]; k = 14; r = rng.dirichlet((1, 1, 1), (len(tri), k)); pt = np.einsum("fkj,fji->fki", r, np.stack([a, b_, c], 1)).reshape(-1, 3); u = np.einsum("fkj,fji->fki", r, uv[tri]).reshape(-1, 2) % 1
        nn = np.cross(b_ - a, c - a); nn /= np.linalg.norm(nn, axis=1, keepdims=True) + 1e-9; L = np.repeat(0.45 + 0.55 * np.abs(nn @ [0.5, 0.6, -0.62]), k)
        ca, sa = np.cos(0.6), np.sin(0.6); X = -(pt[:, 0] * ca + pt[:, 2] * sa); Z = pt[:, 2] * ca - pt[:, 0] * sa; sc = 105
        x, y = (W / 2 + X * sc).astype(int), (H - 40 - pt[:, 1] * sc).astype(int); ok = (x >= 0) & (x < W) & (y >= 0) & (y < H); col = np.clip(tx[(u[:, 1] * (tx.shape[0] - 1)).astype(int), (u[:, 0] * (tx.shape[1] - 1)).astype(int)] * L[:, None] * 1.7, 0, 255)
        x, y, Z, col = x[ok], y[ok], Z[ok], col[ok]; o = np.argsort(-Z); x, y, Z, col = x[o], y[o], Z[o], col[o]; g = Z <= zb[y, x]; img[y[g], x[g]] = col[g]; np.minimum.at(zb, (y, x), Z)
    im = Image.fromarray(img); ImageDraw.Draw(im).text((8, 8), spec, fill=(255, 255, 255)); tiles.append(np.asarray(im))
while len(tiles) % 4: tiles.append(np.full((H, W, 3), 45, np.uint8))
Image.fromarray(np.vstack([np.hstack(tiles[i:i + 4]) for i in range(0, len(tiles), 4)])).save(dest)
