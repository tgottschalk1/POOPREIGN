"""Valheim weapons -> Nightreign weapon parts wp_a_9191..9195(_l): straightened, scaled, on the points (hits, trails, effects) of the native part
of the same class; the bow on the bones and animations of wp_a_1406.

    tools/.venv/Scripts/python.exe tools/weapons/viking/parts.py [--parts] [--preview] [key ...]     (after models.py --export)
Part frame, measured on native parts: weapon along -y, hand at the origin, the WIDE side along x (sword edges +-0.11 in x, hammer heads along x,
a halberd's main blade at -x), thin side z. A bow: upper limb -y, string at x = +0.173. Author frame (convert.to_part): x = x, y = part z, z = -part y."""
import json, shutil, subprocess, sys
import numpy as np
from PIL import Image
import models as M
ROOT, OUT = M.ROOT, M.OUT; DONOR = ROOT/"extracted/viking/donor"; TOOL, NEXT = ROOT/"tools/NrTool/bin/out/NrTool.exe", ROOT/"tools/NrTool/bin/next/NrTool.exe"
# key: native part, scale, shift along the weapon (m, + = more in front of the hand)
FIT = {"vh_stagbreaker": ("wp_a_0803", 1.15, 0.), "vh_frostner": ("wp_a_0816", 1.05, -.07), "vh_mistwalker": ("wp_a_0200", .88, 0.),
       "vh_atgeir_blackmetal": ("wp_a_1001", .95, -.06), "vh_draugr_fang": ("wp_a_1406", .68, 0.)}
STRING_X, TIP3, TIP1 = .173, .447, .51        # native string at rest, heights of the string bones 3 and 1


def tool(exe, *a):
    r = subprocess.run([str(exe), *map(str, a)], capture_output=True, text=True, encoding="utf-8", errors="replace")
    if r.returncode: raise SystemExit(f"{a[0]} failed: {(r.stdout+r.stderr)[-600:]}")
    return r.stdout.strip()


def unit(v): return v/np.linalg.norm(v)


def pieces(P, T):
    """connected pieces by position: label per vertex"""
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import connected_components
    u, inv = np.unique(P.round(5), axis=0, return_inverse=True); t = inv.ravel()[T]; e = np.r_[t[:, :2], t[:, 1:]]
    return connected_components(coo_matrix((np.ones(len(e)), (e[:, 0], e[:, 1])), shape=(len(u),)*2), directed=False)[1][inv.ravel()]


def frame(key, P, T):
    """rows = author x, y, z in the raw frame, and the raw point that belongs into the hand"""
    if key == "vh_atgeir_blackmetal":                       # the shaft runs askew in Valheim's hand; main blade = the piece reaching furthest
        lab = pieces(P, T); a = unit(np.array((-.345, -.132, .929))); main = lab[np.argmax(P @ a)]; shaft = P[lab == np.bincount(lab).argmax()]
        q = P[lab == lab[np.argmin(P @ a)]]; q = q[(q @ a > -.35) & (q @ a < 1.1)]; o = q.mean(0); z = unit(np.linalg.svd(q-o)[2][0]); z = z*np.sign(z @ a)
        side = P[lab == main].mean(0)-o; side -= z*(side @ z); x = -unit(side); return np.array((x, np.cross(z, x), z)), o-z*(o @ z)
    if key == "vh_draugr_fang":
        lab = pieces(P, T); s = [np.flatnonzero(lab == k) for k in np.unique(lab) if (lab == k).sum() < 50]; q = P[np.concatenate(s)]; z = unit(np.linalg.svd(q-q.mean(0))[2][0]); z *= np.sign(z[2])
        x = q.mean(0); x = unit(x-z*(x @ z)); return np.array((x, np.cross(z, x), z)), None
    return np.eye(3), np.zeros(3)


def tangents(P, N, U, T):
    e1, e2 = P[T[:, 1]]-P[T[:, 0]], P[T[:, 2]]-P[T[:, 0]]; d1, d2 = U[T[:, 1]]-U[T[:, 0]], U[T[:, 2]]-U[T[:, 0]]
    det = d1[:, 0]*d2[:, 1]-d2[:, 0]*d1[:, 1]; ok = np.where(np.abs(det) < 1e-12, 0, np.sign(det))[:, None]; t, b = np.zeros_like(P), np.zeros_like(P)
    for k in range(3): np.add.at(t, T[:, k], ok*(e1*d2[:, 1:]-e2*d1[:, 1:])); np.add.at(b, T[:, k], ok*(e2*d1[:, :1]-e1*d2[:, :1]))
    t -= N*(t*N).sum(1, keepdims=True); l = np.linalg.norm(t, axis=1, keepdims=True); alt = np.cross(N, np.where(np.abs(N[:, :1]) < .9, [[1., 0, 0]], [[0, 1., 0]])); alt /= np.linalg.norm(alt, axis=1, keepdims=True)
    t = np.where(l > 1e-9, t/np.maximum(l, 1e-9), alt); return np.c_[t, np.where((np.cross(N, t)*b).sum(1) < 0, -1., 1.)]


def cut(g, faces, heights):
    """splits the string's long triangles at these heights (author z), so it can bend there"""
    V = [np.r_[p, n, u] for p, n, u in zip(g["positions"], g["normals"], g["uvs"])]; todo = [tuple(t) for t in g["triangles"][faces]]
    keep = [tuple(t) for t in np.delete(g["triangles"], faces, 0)]
    for h in heights:
        nxt = []
        for t in todo:
            z = [V[i][2]-h for i in t]
            if min(z) > -1e-6 or max(z) < 1e-6: nxt.append(t); continue
            poly = []
            for i in range(3):
                a, b = t[i], t[(i+1) % 3]; za, zb = z[i], z[(i+1) % 3]; poly.append((a, za))
                if za*zb < -1e-12: w = za/(za-zb); V.append(V[a]*(1-w)+V[b]*w); poly.append((len(V)-1, 0.))
            for s in (1, -1):
                q = [i for i, zi in poly if zi*s >= -1e-9]; nxt += [(q[0], q[k], q[k+1]) for k in range(1, len(q)-1)]
        todo = nxt
    A = np.array(V); n = A[:, 3:6]; return dict(positions=A[:, :3], normals=n/np.linalg.norm(n, axis=1, keepdims=True), uvs=A[:, 6:8], triangles=np.array(keep+todo)), np.unique(np.array(todo))


def bow_bones(p, string):
    y = abs(p[1]); side = "Upper" if p[1] < 0 else "Lower"
    if string:
        if y <= TIP3: return {"NockingPoint": 1-y/TIP3, f"{side}String_3": y/TIP3}
        w = min(1., (y-TIP3)/(TIP1-TIP3)); return {f"{side}String_3": 1-w, f"{side}String_1": w}
    w = float(np.clip((y-.10)/.10, 0, 1)); return {"Body": 1-w, f"{side}Limb": w}


def build(key):
    z = np.load(OUT/key/"raw.npz"); P, N, U, T = (z[k] for k in ("positions", "normals", "uvs", "triangles")); native, scale, shift = FIT[key]
    R, o = frame(key, P, T); assert abs(np.linalg.det(R)-1) < 1e-6; string = None; lab = pieces(P, T) if o is None else None
    N = N @ R.T; P = P @ R.T*scale if o is None else (P-o) @ R.T*scale+(0, 0, shift)
    if lab is not None:                                     # grip onto the hand line, string onto the native one
        small = np.isin(lab, [k for k in np.unique(lab) if (lab == k).sum() < 50]); grip = P[~small & (np.abs(P[:, 2]) < .05)]
        P[:, 2] -= (P[small, 2].min()+P[small, 2].max())/2; P[:, 1] -= P[small, 1].mean(); gx = (grip[:, 0].min()+grip[:, 0].max())/2; sx = P[small, 0].mean()
        print("   grip x", round(gx, 3), "string x", round(sx, 3), "-> stretch", round(STRING_X/(sx-gx), 3)); P[:, 0] = (P[:, 0]-gx)*STRING_X/(sx-gx)
    g = dict(positions=P, normals=N, uvs=U, triangles=T)
    if lab is not None: g, string = cut(g, np.flatnonzero(small[T].all(1)), [0., .15, -.15, .3, -.3, TIP3, -TIP3])
    fn = np.cross(g["positions"][g["triangles"][:, 1]]-g["positions"][g["triangles"][:, 0]], g["positions"][g["triangles"][:, 2]]-g["positions"][g["triangles"][:, 0]])
    g["tangents"] = tangents(g["positions"], g["normals"], g["uvs"], g["triangles"]); assert (fn*g["normals"][g["triangles"]].mean(1)).sum() > 0
    return g, string


def textures(key):
    mat = key+"_nr"; out = {}
    for r in "anm":
        im = Image.open(OUT/f"textures/{key}_{r}.png")
        if r == "n": c = im.split(); im = Image.merge("RGB", (c[0], c[1].point(lambda v: 255-v), c[2]))       # Unity's green points up, the engine's down
        im = im.resize((im.width*4, im.height*4), Image.NEAREST); im.save(OUT/f"textures/{mat}_{r}.png"); out[r] = im      # hard pixels as in Valheim
    return mat, {**out, "e": None}


def main():
    keys = [k for k in M.WEAPONS if k in sys.argv] or list(M.WEAPONS)
    import convert; convert.OUT = OUT; from convert import to_part
    if not (OUT/"donor").exists(): shutil.copytree(ROOT/"extracted/block/models/donor", OUT/"donor")
    shots = []
    for key in keys:
        g, string = build(key); mat, tex = textures(key); p = g["positions"]; native, *_ = FIT[key]; number = M.WEAPONS[key][1]
        print(key, len(p), "vertices", len(g["triangles"]), "triangles, part frame", to_part(p).min(0).round(3), to_part(p).max(0).round(3))
        np.savez_compressed(OUT/key/"mesh.npz", **{f"{mat}.{k}": v for k, v in g.items()}); reach = float(p[:, 2].max())
        (OUT/key/"points.json").write_text(json.dumps({"points": {"muzzle": (0, 0, reach), "butt": (0, 0, float(p[:, 2].min()))}}))
        dump = DONOR/f"{native}.json"; tool(TOOL, "flver-mesh-dump", DONOR/f"{native}.partsbnd.dcx", dump); nat = json.loads(dump.read_text(encoding="utf-8")); NP = np.array(nat["positions"])
        if string is not None:
            q = to_part(p).round(6); on = set(string.tolist()); rows = {}
            for i, v in enumerate(q):
                b = {k: round(float(w), 4) for k, w in bow_bones(v, i in on).items() if w > 1e-4}; row = dict(p=v.tolist(), b=list(b), w=list(b.values()))
                assert rows.setdefault(tuple(v), row)["b"] == row["b"], "one position with two weights"
            (OUT/key/"skin.json").write_text(json.dumps(list(rows.values())))
        if "--parts" in sys.argv:
            convert.convert(key, number, False)
            for s in ("", "_l"):
                f, d = OUT/f"wp_a_{number}{s}.partsbnd.dcx", DONOR/f"{native}{s}.partsbnd.dcx"
                if string is not None: print(tool(NEXT, "parts-skin", f, d, OUT/key/"skin.json", f))
                else: print(tool(TOOL, "parts-graft", f, d, f, f"{reach/-NP[:, 1].min():.4f}"))
                out = OUT/key/f"check{s}.json"; tool(TOOL, "flver-mesh-dump", f, out); c = json.loads(out.read_text(encoding="utf-8")); C = np.array(c["positions"]); W = to_part(p)
                assert len(c["faces"]) == len(g["triangles"]) and np.allclose(C.min(0), W.min(0), atol=2e-3) and np.allclose(C.max(0), W.max(0), atol=2e-3), "read back differs"
                print("  read back ok:", f.name, len(C), "vertices, points", {x["id"]: np.round(x["position"], 3).tolist() for x in c["dummies"] if x["id"] in (100, 300, 301, 302, 310, 312)})
        if "--preview" in sys.argv:
            from preview import render
            F = np.array(nat["faces"]); a = NP[F]; n = np.cross(a[:, 1]-a[:, 0], a[:, 2]-a[:, 0]); soup = a.reshape(-1, 3); nn = np.repeat(n/np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-12), 3, 0); own = to_part(p)
            grey = {"a": Image.new("RGB", (4, 4), (120, 120, 125)), "n": Image.new("RGB", (4, 4), (128, 128, 255)), "m": Image.new("L", (4, 4), 30), "e": None}; red = {**grey, "a": Image.new("RGB", (4, 4), (255, 30, 30))}
            box = np.array([[x, y, z_] for x in (-1, 1) for y in (-1, 1) for z_ in (-1, 1)], float)*(.12, .006, .12); bt = np.array([(0, 1, 3), (0, 3, 2), (4, 6, 7), (4, 7, 5), (0, 4, 5), (0, 5, 1), (2, 3, 7), (2, 7, 6), (0, 2, 6), (0, 6, 4), (1, 5, 7), (1, 7, 3)])
            for view in (0, 1):                             # wide side, thin side; lying down, tip to the right; ours below, native above, true relative size
                def turned(v): return np.stack([-v[..., 1], v[..., 0] if view == 0 else v[..., 2], v[..., 2] if view == 0 else -v[..., 0]], -1)
                gap = max(own[:, 0].max()-own[:, 0].min(), NP[:, 0].max()-NP[:, 0].min())+.12 if view == 0 else .32
                def mesh(v, nr, uv, tri, up, tan=None): q = turned(v)+(0, up, 0); m = turned(nr); return dict(positions=q, normals=m, uvs=uv, triangles=tri, tangents=np.c_[turned(tan[:, :3]), tan[:, 3]] if tan is not None else np.c_[np.roll(m, 1, 1), np.ones(len(m))])
                bn = box/np.linalg.norm(box, axis=1, keepdims=True); from_author = np.c_[to_part(g["tangents"][:, :3]), g["tangents"][:, 3]]
                G = {"own": mesh(own, to_part(g["normals"]), g["uvs"], g["triangles"], 0, from_author), "native": mesh(soup, nn, np.zeros((len(soup), 2)), np.arange(len(soup)).reshape(-1, 3), gap)}
                for k, u in (("h1", 0), ("h2", gap)): G[k] = mesh(box, bn, np.zeros((8, 2)), bt, u)
                shots.append(render(G, {"own": tex, "native": grey, "h1": red, "h2": red}, (900, 520 if view == 0 else 300), yaw=0, pitch=0, cull=False))
                shots[-1].save(OUT/f"preview_{key}_{'wide' if view == 0 else 'thin'}.png")


if __name__ == "__main__": main()
