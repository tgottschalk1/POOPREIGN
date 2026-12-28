"""Valheim weapons as Nightreign weapon parts (docs/BLOCK_AND_VIKING_WEAPONS.md), read from the owner's own install (tools/valheim).

    tools/.venv/Scripts/python.exe tools/weapons/viking/models.py [--export] [--preview] [--parts]
The prefab's "attach" child is what Valheim puts into the hand: its origin is the hand, +z runs along the weapon.
Author frame as in tools/weapons/block/models.py: z forward along the weapon, y up, hand at the origin."""
import json, sys
from pathlib import Path
import numpy as np
from PIL import Image
ROOT = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(ROOT/"tools/valheim"), str(ROOT/"tools/nightwatch/models")]
OUT = ROOT/"extracted/viking/models"
# key: prefab, model number
WEAPONS = {"vh_stagbreaker": ("SledgeStagbreaker", 9191), "vh_frostner": ("MaceSilver", 9192), "vh_mistwalker": ("SwordMistwalker", 9193),
           "vh_atgeir_blackmetal": ("AtgeirBlackmetal", 9194), "vh_draugr_fang": ("BowDraugrFang", 9195)}


def export():
    import vh_unity as vu
    from UnityPy.helpers.MeshHelper import MeshHandler
    path = {k: f"Assets/GameElements/Items/weapons/{p}.prefab" for k, (p, _) in WEAPONS.items()}
    env = vu.load_for(*path.values())
    def comps(go):
        for c in go.m_Component:
            try: yield (c.component if hasattr(c, "component") else c[1]).deref()
            except Exception: pass                                                  # noqa: BLE001 (scripts outside the bundles)
    def mat(t):
        x, y, z, w = (getattr(t.m_LocalRotation, k) for k in "xyzw"); s, p = t.m_LocalScale, t.m_LocalPosition
        r = np.array([[1-2*(y*y+z*z), 2*(x*y-z*w), 2*(x*z+y*w)], [2*(x*y+z*w), 1-2*(x*x+z*z), 2*(y*z-x*w)], [2*(x*z-y*w), 2*(y*z+x*w), 1-2*(x*x+y*y)]])
        m = np.eye(4); m[:3, :3] = r*np.array([s.x, s.y, s.z]); m[:3, 3] = (p.x, p.y, p.z); return m
    for key, p in path.items():
        go = vu.prefab(env, p); parts = {}
        def visit(g, m, inside):
            cs = list(comps(g)); t = next(c for c in cs if c.type.name == "Transform").read()
            here = np.eye(4) if g.m_Name == "attach" else m @ mat(t); inside = inside or g.m_Name == "attach"
            f = next((c for c in cs if c.type.name == "MeshFilter"), None); r = next((c for c in cs if c.type.name == "MeshRenderer"), None)
            if inside and f is not None and r is not None and g.m_IsActive:
                mesh = f.read().m_Mesh.read(); h = MeshHandler(mesh); h.process(); mt = r.read().m_Materials[0].read(); name = mt.m_Name
                P = np.array(h.m_Vertices, float).reshape(-1, 3); N = np.array(h.m_Normals, float).reshape(len(P), -1)[:, :3]; U = np.array(h.m_UV0, float).reshape(len(P), -1)[:, :2]
                T = np.concatenate([np.array(x, int).reshape(-1, 3) for x in h.get_triangles()])
                P = (np.c_[P, np.ones(len(P))] @ here.T)[:, :3]; N = N @ np.linalg.inv(here[:3, :3]); N /= np.maximum(np.linalg.norm(N, axis=1, keepdims=True), 1e-9)
                P[:, 0] *= -1; N[:, 0] *= -1                                         # Unity is left-handed
                q = parts.setdefault(name, dict(P=[], N=[], U=[], T=[], n=0, mat=mt)); q["P"].append(P); q["N"].append(N); q["U"].append(U); q["T"].append(T+q["n"]); q["n"] += len(P)
            for c in t.m_Children: visit(c.read().m_GameObject.read(), here, inside)
        visit(go, np.eye(4), False); d = OUT/key; d.mkdir(parents=True, exist_ok=True); groups = {}
        for name, q in parts.items():
            P, N, U, T = (np.concatenate(q[k]) for k in "PNUT"); fn = np.cross(P[T[:, 1]]-P[T[:, 0]], P[T[:, 2]]-P[T[:, 0]]); agree = np.sum(fn*N[T].mean(1), 1)
            if agree.sum() < 0: T = T[:, ::-1]
            groups[key] = dict(positions=P, normals=N, uvs=np.c_[U[:, 0], 1-U[:, 1]], triangles=T); props = q["mat"].m_SavedProperties; tex = {a: b.m_Texture for a, b in props.m_TexEnvs if b.m_Texture.m_PathID}
            col = {a: b for a, b in props.m_Colors}.get("_Color"); img = tex["_MainTex"].read().image.convert("RGB"); a = np.asarray(img, float)
            if col is not None: a = a*np.array([col.r, col.g, col.b])
            Image.fromarray(np.clip(a, 0, 255).astype("uint8")).save(OUT/f"textures/{key}_a.png")
            n = tex["_BumpMap"].read().image.convert("RGBA"); b = np.asarray(n).astype(int)
            xy = b[..., [3, 1]] if b[..., 0].min() > 240 or np.ptp(b[..., 3]) > 20 else b[..., [0, 1]]    # DXT5nm: x in alpha
            v = xy/127.5-1; zc = np.sqrt(np.clip(1-(v**2).sum(-1), 0, 1)); Image.fromarray(np.clip(np.dstack([v, zc])*127.5+127.5, 0, 255).astype("uint8")).save(OUT/f"textures/{key}_n.png")
            fl = dict(props.m_Floats); mg = tex.get("_MetallicGlossMap")
            m = np.asarray(mg.read().image.convert("RGBA"))[..., 0] if mg is not None else np.full((64, 64), int(255*fl.get("_Metallic", 0)), "uint8"); Image.fromarray(m).save(OUT/f"textures/{key}_m.png")
            if "_EmissionMap" in tex: tex["_EmissionMap"].read().image.convert("RGB").save(OUT/f"textures/{key}_e.png")
            print(key, name, len(P), "vertices", len(T), "triangles", P.min(0).round(3), P.max(0).round(3), img.size, "winding agrees", round(float((np.sign(agree)==np.sign(agree.sum())).mean()), 3), {a: (round(b.r, 2), round(b.g, 2), round(b.b, 2)) for a, b in props.m_Colors if a in ("_Color", "_EmissionColor")})
        assert len(groups) == 1; g = groups[key]; np.savez_compressed(d/"raw.npz", **g)


def main():
    if "--export" in sys.argv: export()
    if "--preview" in sys.argv:
        from preview import render, sheet_of
        shots = []
        for key in WEAPONS:
            z = np.load(OUT/key/"raw.npz"); g = {k: z[k] for k in z.files}; g["tangents"] = np.c_[np.roll(g["normals"], 1, 1), np.ones(len(g["normals"]))]
            tex = {r: Image.open(OUT/f"textures/{key}_{r}.png") for r in "anm"}; tex["e"] = None
            for yaw, pitch in ((-90, 0), (-90, 85)): shots.append(render({key: g}, {key: tex}, (700, 330), yaw=yaw, pitch=pitch))
        sheet_of(shots).save(OUT/"raw.png")


if __name__ == "__main__": main()
