"""Contact sheets of converted creatures in motion, framed to fit, with a skin-stretch figure per picture. look.py <out folder> key ...
Row 1: bind pose front / side, idle, walk x3, run x2; then every attack at 4 moments. Text: clip, time, share of skin edges stretched over 2x."""
import json, sys, io, struct
from pathlib import Path
import numpy as np
from PIL import Image, ImageDraw
sys.path.insert(0, str(Path(__file__).parent)); from lotf_extract import OUT, ROOT, world
sys.path.insert(0, str(ROOT/"tools/convert")); from hk_spline import decode_clip
def dds(p):
    b = bytearray(p.read_bytes())
    if b[84:88] == b"DX10": f = struct.unpack_from("<I", b, 128)[0]; struct.pack_into("<I", b, 128, {72: 71, 78: 77}.get(f, f))
    return Image.open(io.BytesIO(bytes(b))).convert("RGBA")
def mat(t, q, s):
    x, y, z, w = np.moveaxis(q, -1, 0); R = np.stack([np.stack([1-2*(y*y+z*z), 2*(x*y-z*w), 2*(x*z+y*w)], -1), np.stack([2*(x*y+z*w), 1-2*(x*x+z*z), 2*(y*z-x*w)], -1), np.stack([2*(x*z-y*w), 2*(y*z+x*w), 1-2*(x*x+y*y)], -1)], -2)
    m = np.zeros((len(t), 4, 4)); m[:, :3, :3] = R*s[:, None, :]; m[:, :3, 3] = t; m[:, 3, 3] = 1; return m
def sheet(key, dest, W=330, H=330, cols=8, only=None):
    d = OUT/key; M = json.loads((d/"model.json").read_text()); B = json.loads((d/"skeleton.json").read_text())["bones"]; C = {v["name"]: (k, v) for k, v in json.loads((d/"clips.json").read_text()).items()}
    par = [b["parent"] for b in B]; bind = world(par, *[np.array([b[k][:n] for b in B], float) for k, n in (("t", 3), ("r", 4), ("s", 3))]); inv = np.linalg.inv(mat(*bind)); rng = np.random.default_rng(1); parts = []
    for me in M["meshes"]:
        p, bi, bw, uv, tri = (np.array(me[k]) for k in ("positions", "bone_indices", "bone_weights", "uvs", "triangles")); mt = M["materials"][me["material"]]; tx = dds(d/"textures"/(mt["albedo"]+".dds")); tx.thumbnail((512, 512)); tx = np.asarray(tx)
        k = max(3, min(40, 260000//max(1, len(tri)*len(M["meshes"])))); r = rng.dirichlet((1, 1, 1), (len(tri), k)); u = np.einsum("fkj,fji->fki", r, uv[tri]).reshape(-1, 2) % 1
        c = tx[(u[:, 1]*(tx.shape[0]-1)).astype(int), (u[:, 0]*(tx.shape[1]-1)).astype(int)]; see = c[:, 3] > 85 if mt.get("alpha_cutoff") else np.ones(len(c), bool)
        e = np.concatenate([tri[:, [0, 1]], tri[:, [1, 2]]]); L = np.linalg.norm(p[e[:, 0]]-p[e[:, 1]], axis=1); parts.append((np.c_[p, np.ones(len(p))], bi, bw, tri, r, k, c[:, :3], see, e, L))
    pts = np.concatenate([x[0][:, :3] for x in parts]); size = max(np.percentile(pts[:, 1], 99.5), (np.percentile(pts, 99.5, 0)-np.percentile(pts, .5, 0)).max()); sc = H*.62/size; tiles = []
    todo = [("bind", 0, .0), ("bind", 0, 1.57)]
    for n, ts in (("Idle", (.3,)), ("WalkF", (.1, .4, .7)), ("Run", (.2, .6))):
        if n in C: todo += [(n, t, .7) for t in ts]
    for n, (_, v) in C.items():
        if n not in ("Idle", "WalkF", "Run") and (not only or n in only): todo += [(n, t, .7) for t in (.2, .4, .6, .8)]
    cache = {}
    for n, t, ang in todo:
        if n == "bind": m, sec = np.repeat(np.eye(4)[None], len(B), 0), 0
        else:
            if n not in cache:
                clip = json.loads((d/"clips"/f"{C[n][0]}.json").read_text()); cache = {n: (clip, decode_clip(clip, clip["spline"]["numFrames"]-1) if False else None)}
            clip = cache[n][0]; nf = clip["spline"]["numFrames"]; f = decode_clip(clip, int(t*(nf-1))); f = [f[i] for i in range(len(f))]; m = mat(*world(par, *(np.array([x[k] for x in f], float) for k in range(3))))@inv; sec = t*C[n][1]["duration"]
        img = np.full((H, W, 3), 46, np.uint8); zb = np.full(H*W, 1e9); bad = tot = 0; ca, sa = np.cos(ang), np.sin(ang)
        for h, bi, bw, tri, r, k, col, see, e, L in parts:
            q = np.einsum("vb,vbij,vj->vi", bw, m[bi], h)[:, :3]; l2 = np.linalg.norm(q[e[:, 0]]-q[e[:, 1]], axis=1); ok = L > .004; bad += ((l2 > 2.2*L+.02) & ok).sum(); tot += ok.sum()
            a, b, c = q[tri[:, 0]], q[tri[:, 1]], q[tri[:, 2]]; pt = np.einsum("fkj,fji->fki", r, np.stack([a, b, c], 1)).reshape(-1, 3); nn = np.cross(b-a, c-a); nn /= np.linalg.norm(nn, axis=1, keepdims=True)+1e-9; li = np.repeat(.5+.6*np.abs(nn@[.4, .6, -.69]), k)
            X = -(pt[:, 0]*ca+pt[:, 2]*sa); Z = pt[:, 2]*ca-pt[:, 0]*sa; x, y = (W/2+X*sc).astype(int), (H*.86-pt[:, 1]*sc).astype(int); g = (x >= 0) & (x < W) & (y >= 0) & (y < H) & see
            ii = y[g]*W+x[g]; zz = Z[g]; cc = np.clip(col[g]*1.5*li[g][:, None], 0, 255).astype("u1"); o = np.argsort(-zz); ii, zz, cc = ii[o], zz[o], cc[o]; w = zz <= zb[ii]; img.reshape(-1, 3)[ii[w]] = cc[w]; np.minimum.at(zb, ii, zz)
        gy = int(H*.86); img[gy, ::4] = (110, 90, 60); im = Image.fromarray(img); ImageDraw.Draw(im).text((5, 4), f"{n} {sec:.2f}s  str {100*bad/max(1, tot):.1f}%", fill=(255, 90, 90) if bad/max(1, tot) > .01 else (235, 235, 235)); tiles.append(np.asarray(im))
    while len(tiles) % cols: tiles.append(np.full((H, W, 3), 46, np.uint8))
    Image.fromarray(np.vstack([np.hstack(tiles[i:i+cols]) for i in range(0, len(tiles), cols)])).save(dest); print(key, len(todo), "pictures", f"height {size:.1f} m", flush=True)
if __name__ == "__main__":
    out = Path(sys.argv[1]); out.mkdir(parents=True, exist_ok=True)
    for k in sys.argv[2:]:
        try: sheet(k, out/f"{k}.png")
        except Exception as x: print(k, "FAILED", repr(x), flush=True)
