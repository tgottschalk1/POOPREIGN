"""Unity effect prefab -> engine-neutral effect description ("effect IR") + baked textures.

Generic for any Unity game (the RoR2 layer only decides *which* prefabs and how they are used: ror2_fxr.py). The IR
keeps what Unity's particle systems actually simulate instead of a reduced sprite list, so a native converter
(tools/fx/fxr_build.mjs -> Nightreign FXR) can rebuild each effect with the source's timing, shapes, curves and blend:

  effect = {"name", "duration" (DestroyOnTimer / longest system), "apply_scale" (EffectComponent.applyScale: the
            spawner scales the effect, e.g. by the blast radius), "nodes": [node]}
  node   = {"name", "pos" [x,y,z] (local, metres, parent scale applied), "euler" [x,y,z] (Unity local euler degrees,
            applied Z -> X -> Y), "scale" (accumulated uniform scale), "scale_curve" (ObjectScaleCurve on this object:
            {"t", "keys"}), "alpha_curve" (AnimateShaderAlpha), "children": [node], plus at most one of:
     "particles": ParticleSystem (main, emission, shape, velocity / limit / force, colour / size / rotation over life,
                  texture sheet) + renderer (mode, stretch, material)
     "line":      LineRenderer (points, width, colour gradient, material)
     "trail":     TrailRenderer (time, width, colour gradient, material)
     "light":     Light (+ LightIntensityCurve)
     "mesh":      MeshRenderer (static textured mesh: sprite of its bounds)}
  values: MinMaxCurve -> {"c": v} | {"r": [min, max]} | {"k": [[t, v]...], "s": scale} | {"kk": [[t, min, max]...], "s"}
          MinMaxGradient -> {"c": rgba} | {"r": [rgba, rgba]} | {"g": [[t, r, g, b, a]...]} | {"gg": [grad, grad]}
  material = {"name", "tex" (PNG in the texture folder, <= MAX_TEX px, straight alpha), "src_size" (source texture px), "blend" add|alpha|multiply,
              "tint" rgba, "boost", "remap" (Cloud Remap: the texture holds the ramp colour, alpha = source intensity, so
              an alpha threshold reproduces the source's erosion-style fade), "cutoff", "soft"}
Everything is in Unity units/axes (left-handed, +Z forward, +Y up), which match Nightreign's effect space for effects
spawned on a dummy whose forward is the source's forward.
"""
import math
from pathlib import Path

import numpy as np

import ror2_unity as u

MAX_TEX = 512  # 256 blurred the large world effects (novas, beams, explosions: 367 used parts at the cap)
SHAPES = {0: "sphere", 1: "sphere", 2: "hemisphere", 3: "hemisphere", 4: "cone", 5: "box", 6: "mesh", 7: "cone", 8: "cone",
          9: "cone", 10: "circle", 11: "circle", 12: "edge", 13: "mesh", 14: "mesh", 15: "box", 16: "box", 17: "donut",
          18: "rectangle", 19: "mesh", 20: "mesh"}
RENDER_MODES = {0: "billboard", 1: "stretch", 2: "horizontal", 3: "vertical", 4: "mesh", 5: "none"}


# ------------------------------------------------------------------------------------------------ curves / values

def hermite(keys, t):
    """Unity AnimationCurve value at t (cubic Hermite with the keys' slopes, as Unity evaluates)."""
    if not keys:
        return 0.0
    if t <= keys[0]["time"]:
        return float(keys[0]["value"])
    for a, b in zip(keys, keys[1:]):
        if t <= b["time"]:
            dt = max(1e-6, b["time"] - a["time"])
            s = (t - a["time"]) / dt
            m0 = a.get("outSlope", 0.0) * dt
            m1 = b.get("inSlope", 0.0) * dt
            if not (math.isfinite(m0) and math.isfinite(m1)):  # stepped keys
                return float(a["value"])
            h00, h10, h01, h11 = 2 * s ** 3 - 3 * s ** 2 + 1, s ** 3 - 2 * s ** 2 + s, -2 * s ** 3 + 3 * s ** 2, s ** 3 - s ** 2
            return float(h00 * a["value"] + h10 * m0 + h01 * b["value"] + h11 * m1)
    return float(keys[-1]["value"])


def curve(c, n=9, t0=0.0, t1=1.0):
    """AnimationCurve (dict with m_Curve) -> [[t, v]] at n points over [t0, t1]; [] when empty."""
    keys = (c or {}).get("m_Curve") or []
    if not keys:
        return []
    if len(keys) == 1:
        return [[t0, round(float(keys[0]["value"]), 4)], [t1, round(float(keys[0]["value"]), 4)]]
    return [[round(t0 + (t1 - t0) * i / (n - 1), 4), round(hermite(keys, t0 + (t1 - t0) * i / (n - 1)), 4)] for i in range(n)]


def mm(v, default=0.0):
    """Unity MinMaxCurve -> IR value."""
    if isinstance(v, (int, float)):
        return {"c": float(v)}
    if not isinstance(v, dict):
        return {"c": default}
    state = v.get("minMaxState", 0)
    s = float(v.get("scalar", default))
    if state == 3:
        lo, hi = float(v.get("minScalar", s)), s
        return {"c": hi} if abs(hi - lo) < 1e-6 else {"r": [min(lo, hi), max(lo, hi)]}
    if state == 1:
        k = curve(v.get("maxCurve"))
        return {"k": k, "s": s} if k else {"c": s}
    if state == 2:
        hi, lo = curve(v.get("maxCurve")), curve(v.get("minCurve"))
        if hi and lo:
            return {"kk": [[a[0], b[1], a[1]] for a, b in zip(hi, lo)], "s": s}
        return {"k": hi or lo, "s": s} if (hi or lo) else {"c": s}
    return {"c": s}


def mm_mean(v):
    """Representative scalar of an IR value."""
    if "c" in v:
        return v["c"]
    if "r" in v:
        return sum(v["r"]) / 2
    if "k" in v:
        return v["s"] * sum(x[1] for x in v["k"]) / len(v["k"])
    if "kk" in v:
        return v["s"] * sum((x[1] + x[2]) / 2 for x in v["kk"]) / len(v["kk"])
    return 0.0


def mm_range(v):
    if "c" in v:
        return [v["c"], v["c"]]
    if "r" in v:
        return list(v["r"])
    m = mm_mean(v)
    return [m, m]


def _rgba(c):
    return [round(float(c.get(k, 1.0)), 4) for k in ("r", "g", "b", "a")]


def gradient(g):
    """Unity Gradient -> [[t, r, g, b, a]] at the union of its colour and alpha key times."""
    if not isinstance(g, dict) or "key0" not in g:
        return []
    nc, na = int(g.get("m_NumColorKeys", 2)), int(g.get("m_NumAlphaKeys", 2))
    ck = [(g[f"ctime{i}"] / 65535, [g[f"key{i}"][k] for k in ("r", "g", "b")]) for i in range(nc)]
    ak = [(g[f"atime{i}"] / 65535, g[f"key{i}"]["a"]) for i in range(na)]
    fixed = g.get("m_Mode", 0) == 1

    def at(keys, t):
        if t <= keys[0][0]:
            return keys[0][1]
        for (t0, v0), (t1, v1) in zip(keys, keys[1:]):
            if t <= t1:
                if fixed:
                    return v1
                f = (t - t0) / max(1e-6, t1 - t0)
                return [x + (y - x) * f for x, y in zip(v0, v1)] if isinstance(v0, list) else v0 + (v1 - v0) * f
        return keys[-1][1]
    times = sorted({round(t, 4) for t, _ in ck} | {round(t, 4) for t, _ in ak} | {0.0, 1.0})
    return [[t, *[round(float(x), 4) for x in at(ck, t)], round(float(at(ak, t)), 4)] for t in times]


def mmg(c):
    """Unity MinMaxGradient -> IR colour value."""
    if not isinstance(c, dict):
        return {"c": [1, 1, 1, 1]}
    state = c.get("minMaxState", 0)
    if state == 1:
        g = gradient(c.get("maxGradient"))
        return {"g": g} if g else {"c": _rgba(c.get("maxColor", {}))}
    if state == 2:
        return {"r": [_rgba(c.get("minColor", {})), _rgba(c.get("maxColor", {}))]}
    if state in (3, 4):
        a, b = gradient(c.get("minGradient")), gradient(c.get("maxGradient"))
        return {"gg": [a or b, b or a]} if (a or b) else {"c": _rgba(c.get("maxColor", {}))}
    return {"c": _rgba(c.get("maxColor", {}))}


def color_mean(v):
    if "c" in v:
        return v["c"]
    if "r" in v:
        return [(a + b) / 2 for a, b in zip(*v["r"])]
    g = v.get("g") or (v.get("gg") or [[]])[0]
    if g:
        return [sum(k[i] for k in g) / len(g) for i in range(1, 5)]
    return [1, 1, 1, 1]


# ------------------------------------------------------------------------------------------------ materials

def _props(mat):
    t = mat.read_typetree()
    sp = t["m_SavedProperties"]
    tex = {k: v["m_Texture"] for k, v in sp["m_TexEnvs"]}
    scales = {k: (v.get("m_Scale", {}).get("x", 1), v.get("m_Scale", {}).get("y", 1)) for k, v in sp["m_TexEnvs"]}
    floats = dict(sp["m_Floats"])
    colors = {k: (c["r"], c["g"], c["b"], c["a"]) for k, c in sp["m_Colors"]}
    keywords = t.get("m_ShaderKeywords") or t.get("m_ValidKeywords") or ""
    return t["m_Name"], tex, floats, colors, scales, keywords


class EffectReader:
    """deref(owner_reader, pptr) -> object reader | None (the game's bundle loader); tex_dir: where baked PNGs go."""

    def __init__(self, deref, tex_dir, material_by_name=None):
        self.deref = deref
        self.tex_dir = Path(tex_dir)
        self.tex_dir.mkdir(parents=True, exist_ok=True)
        self.material_by_name = material_by_name
        self.materials = {}

    # ---- textures
    def _image(self, owner, ptr):
        reader = self.deref(owner, ptr) if ptr and ptr.get("m_PathID") else None
        if reader is None or reader.type.name != "Texture2D":
            return None
        try:
            return reader.read().image.convert("RGBA")
        except Exception:
            return None

    def material(self, mat, mesh=None):
        """Material reader -> IR material (texture baked once per material and mesh). mesh: _mesh_data() of a mesh
        renderer / mesh-mode particle system (its "size" extent, plus the geometry when it could be read)."""
        name, tex, floats, colors, scales, keywords = _props(mat)
        mesh_size = mesh["size"] if mesh else None
        key = name + (f"#mesh{mesh.get('id', '')}" if mesh else "")
        if key in self.materials:
            return self.materials[key]
        from PIL import Image
        lname = name.lower()
        src_blend, dst_blend = floats.get("_SrcBlend", 5), floats.get("_DstBlend", 10)
        blend = "add" if dst_blend == 1 else "multiply" if (src_blend == 2 or dst_blend == 3) else "alpha"
        out = {"name": name, "blend": blend, "tint": [round(float(x), 4) for x in colors.get("_TintColor", colors.get("_Color", (1, 1, 1, 1)))],
               "boost": round(float(floats.get("_Boost", 1.0) or 1.0), 4), "alpha_boost": round(float(floats.get("_AlphaBoost", 1.0) or 1.0), 4),
               "remap": False, "cutoff": round(float(floats.get("_Cutoff", 0.0)), 3), "soft": round(float(floats.get("_InvFade", 0.0)), 3)}
        if "distortion" in lname or floats.get("_Magnitude") is not None and "_MainTex" not in tex:
            out["skip"] = "screen-space distortion"
            self.materials[key] = out
            return out
        main = None
        for slot in ("_MainTex", "_BaseTex", "_Cloud1Tex", "_MaskTex", "_EmTex"):
            main = self._image(mat, tex.get(slot))
            if main is not None:
                break
        cloud = self._image(mat, tex.get("_Cloud1Tex")) if tex.get("_Cloud1Tex") and main is not None else None
        remap = self._image(mat, tex.get("_RemapTex"))
        if main is None:  # untextured: soft round sprite
            r = np.linspace(-1, 1, 64)
            d = np.clip(1 - np.sqrt(r[None, :] ** 2 + r[:, None] ** 2), 0, 1) ** 1.5
            main = Image.fromarray((np.dstack([d, d, d, d]) * 255).astype(np.uint8), "RGBA")
        out["src_size"] = list(main.size)
        main.thumbnail((MAX_TEX, MAX_TEX))
        m = np.asarray(main, dtype=np.float32) / 255.0
        if cloud is not None and cloud.size != main.size:
            cloud = cloud.resize(main.size)
        cloud_k = None
        if cloud is not None and cloud is not main:  # Cloud Remap's scrolling cloud layer: a mild texture in the bake
            cloud_k = 0.8 + 0.4 * np.asarray(cloud, dtype=np.float32)[..., 0] / 255.0  # mean ~1 (it scrolls in RoR2)
        lum = m[..., :3].max(axis=2) * m[..., 3]
        emission = np.array(colors.get("_EmissionColor", (0, 0, 0, 1))[:3], dtype=np.float32)
        if remap is not None:
            # Hopoo Cloud Remap: colour and alpha = ramp(intensity x particle alpha), intensity = the mask texture's
            # value (grey masks store it in every channel, white masks in alpha). The ramp at the texel's intensity is
            # baked - colour and alpha - so fading the particle = raising an alpha threshold (erosion). The old bake
            # multiplied the intensity in twice and by the cloud noise: ramps that are transparent below 60 %
            # (Greater Wisp fire) baked to nothing - invisible wisp bodies and fireballs (2026-10-12 test).
            grey = float(np.abs(m[..., :3] - m[..., 3:4]).mean()) < 0.03 or float(m[..., :3].std()) > 0.02
            inten = m[..., :3].max(axis=2) if grey else m[..., 3]
            if cloud_k is not None:
                inten = inten * cloud_k
            ramp = np.asarray(remap.convert("RGBA").resize((256, max(1, remap.height))), dtype=np.float32) / 255.0
            row = ramp[ramp.shape[0] // 2]
            idx = np.clip((inten * 255).astype(int), 0, 255)
            rgb = row[idx][..., :3]
            a = row[idx][..., 3] * out["alpha_boost"]
            if blend == "add":
                # additive output is colour x alpha and dozens of big sprites overlap (Elder Lemurian flame breath: 60/s,
                # 5-7 m): the texel intensity also weights it, or the screen goes white (2026-10-12 agent test)
                a = a * inten
            a = np.clip(a, 0, 1)
            out["remap"] = True
            out["ramp"] = [[round(i / 7, 3), *[round(float(x), 3) for x in row[min(255, i * 255 // 7)]]] for i in range(8)]
        elif blend == "alpha" and floats.get("_ZWrite", 0) == 1 and emission.max() > 0.2:
            # opaque emissive cloud (Magma Worm fire): dark crust glowing with the emission colour, alpha clipped
            k = np.clip(lum, 0, 1)[..., None] ** 0.8
            glow = np.clip(emission / emission.max(), 0, 1)
            rgb = np.array([0.12, 0.03, 0.01], np.float32) * (1 - k) + glow * k
            a = (lum > max(0.05, out["cutoff"])).astype(np.float32) * np.clip(lum * 4, 0, 1)
            out["tint"], out["boost"] = [1, 1, 1, 1], 1.0
        else:
            rgb = m[..., :3]
            a = m[..., 3] if blend != "add" else np.maximum(m[..., 3] * (lum > 0), lum) if m[..., 3].min() > 0.99 else m[..., 3]
        if mesh_size is not None:
            ext = sorted(abs(x) for x in mesh_size)
            geo = mesh.get("verts") is not None and mesh.get("uv") is not None and len(mesh.get("tris", ())) > 0
            if geo and ext[0] <= 0.6 * ext[2] and not any(w in lname for w in ("debris", "rock", "pebble", "chunk", "stone", "dirt")):
                # swing arcs, rings, cones, shock waves: the mesh itself, UV-textured, seen along its thinnest axis and
                # laid in that plane (a round sprite turned bite arcs into blobs - Lemurian bite, 2026-10-22 audit)
                rgb, a, mesh_size = _raster_mesh(rgb, a, mesh, scales.get("_MainTex", (1, 1)), min(MAX_TEX, max(256, *a.shape)))
                out["mesh_shape"] = "plane"
            elif ext[0] < 0.15 * ext[2]:
                out["mesh_shape"] = "plane"     # quads / rings: the texture as it is, laid in the mesh's plane
            elif any(w in lname for w in ("debris", "rock", "pebble", "chunk", "stone", "dirt")):
                out["mesh_shape"] = "chunk"     # rock debris: a shaded chunk sprite
                rgb, a = _mesh_sprite(rgb, a, mesh_size)
            else:
                out["mesh_shape"] = "sphere"    # shells / bubbles: the texture inside a soft round silhouette
                h_, w_ = a.shape
                yy, xx = np.mgrid[-1:1:h_ * 1j, -1:1:w_ * 1j]
                r_ = np.hypot(xx, yy)
                a = a * np.clip((1 - r_) * 8, 0, 1) * (0.55 + 0.45 * r_ ** 2)  # brighter rim, as a lit shell
            out["mesh_size"] = [round(float(x), 4) for x in mesh_size]
        stem = "".join(ch if ch.isalnum() else "_" for ch in key)[:56]
        img = (np.dstack([np.clip(rgb, 0, 1), np.clip(a, 0, 1)]) * 255).astype(np.uint8)
        Image.fromarray(img, "RGBA").save(self.tex_dir / f"{stem}.png")
        out["tex"] = f"{stem}.png"
        out["size"] = [int(img.shape[1]), int(img.shape[0])]
        w = np.clip(a, 0, 1)
        out["avg"] = [round(float((rgb[..., i] * w).sum() / max(1e-6, w.sum())), 4) for i in range(3)] + [1.0]
        self.materials[key] = out
        return out

    # ---- objects
    def _components(self, go):
        comps = {}
        for ptr in u.components(go):
            try:
                r = ptr.deref()
            except Exception:
                continue
            name = r.type.name
            if name == "MonoBehaviour":
                try:
                    name = "script:" + u.script_name(r.read())
                except Exception:
                    continue
            comps.setdefault(name, r)
        return comps

    def _renderer_material(self, renderer, fallback=None, mesh=None):
        rt = renderer.read_typetree()
        if not rt.get("m_Enabled", 1):
            return None, rt
        mats = rt.get("m_Materials") or []
        mat = self.deref(renderer, mats[0]) if mats and mats[0].get("m_PathID") else None
        if mat is None and fallback and self.material_by_name:
            mat = self.material_by_name(fallback)
        if mat is None or mat.type.name != "Material":
            return None, rt
        try:
            return self.material(mat, mesh), rt
        except Exception as e:  # one bad material never loses the whole effect
            return {"skip": f"material: {e}"}, rt

    def _mesh_data(self, owner, ptr):
        """{"id", "size" (AABB extent), "verts" Nx3, "uv" Nx2, "tris" Mx3} of a mesh PPtr; geometry None if unreadable."""
        builtin = _builtin_mesh(owner, ptr)
        if builtin is not None:
            return builtin
        size = self._mesh_extent(owner, ptr)
        if size is None:
            return None
        out = {"id": ptr.get("m_PathID", ""), "size": size, "verts": None, "uv": None, "tris": ()}
        try:
            from UnityPy.helpers.MeshHelper import MeshHandler
            h = MeshHandler(self.deref(owner, ptr).read())
            h.process()
            out["verts"] = np.array(h.m_Vertices, np.float32)[:, :3]
            out["uv"] = np.array(h.m_UV0, np.float32)[:, :2] if h.m_UV0 else None
            out["tris"] = np.array([t for sub in h.get_triangles() for t in sub], np.int32).reshape(-1, 3)
        except Exception:
            pass
        return out

    def _mesh_extent(self, owner, ptr):
        mesh = self.deref(owner, ptr) if ptr and ptr.get("m_PathID") else None
        if mesh is None:
            return None
        try:
            e = mesh.read_typetree()["m_LocalAABB"]["m_Extent"]
            return [2 * e["x"], 2 * e["y"], 2 * e["z"]]
        except Exception:
            return None

    def read(self, root, fallback_material=None):
        go = root.read() if type(root).__name__ == "ObjectReader" else root
        comps = self._components(go)
        effect = {"name": go.m_Name, "duration": None, "apply_scale": False, "nodes": []}
        if "script:EffectComponent" in comps:
            effect["apply_scale"] = bool(comps["script:EffectComponent"].read_typetree().get("applyScale", 0))
        if "script:DestroyOnTimer" in comps:
            effect["duration"] = float(comps["script:DestroyOnTimer"].read_typetree().get("duration", 0) or 0) or None
        # RoR2 OmniEffect: the prefab ships its element groups switched off and enables them by the effect's scale at
        # runtime (impacts, hit sparks) - all elements are kept on (the spawner's scale picks the size here)
        self._force_children = "script:OmniEffect" in comps
        effect["nodes"] = [self._node(go, 1.0, True, fallback_material)]
        longest = [0.0]

        def visit(n):
            p = n.get("particles")
            if p:
                life = mm_range(p["lifetime"])[1]
                longest[0] = max(longest[0], mm_range(p["delay"])[1] + (0 if p["loop"] else p["duration"]) + life)
            if n.get("light") and n["light"].get("curve_t"):
                longest[0] = max(longest[0], n["light"]["curve_t"])
            for c in n["children"]:
                visit(c)
        visit(effect["nodes"][0])
        if effect["duration"] is None:
            effect["duration"] = round(min(max(longest[0], 0.2), 10.0), 3)
        return effect

    def _node(self, go, parent_scale, is_root, fallback_material, parent_is_root=False):
        tr = u.transform(go)
        p, q, s = tr.m_LocalPosition, tr.m_LocalRotation, tr.m_LocalScale
        local = float(np.cbrt(abs(s.x * s.y * s.z)) or 1.0)
        scale = parent_scale * local
        forced = getattr(self, "_force_children", False) and parent_is_root
        node = {"name": go.m_Name, "active": bool(go.m_IsActive) or forced,
                "pos": [0.0, 0.0, 0.0] if is_root else [round(float(x) * parent_scale, 4) for x in (p.x, p.y, p.z)],
                "euler": [0.0, 0.0, 0.0] if is_root else [round(float(x), 3) for x in _euler_zxy((q.x, q.y, q.z, q.w))],
                "scale": round(scale, 4), "children": []}
        if not node["active"]:
            return node
        comps = self._components(go)
        if "script:ObjectScaleCurve" in comps:
            t = comps["script:ObjectScaleCurve"].read_typetree()
            tmax = float(t.get("timeMax", 1.0) or 1.0)
            k = curve(t.get("overallCurve"), 9, 0.0, 1.0)
            if k:
                node["scale_curve"] = {"t": tmax, "keys": [[round(a * tmax, 4), v] for a, v in k]}
        if "script:AnimateShaderAlpha" in comps:
            t = comps["script:AnimateShaderAlpha"].read_typetree()
            tmax = float(t.get("timeMax", 1.0) or 1.0)
            k = curve(t.get("alphaCurve"), 9, 0.0, 1.0)
            if k:
                node["alpha_curve"] = {"t": tmax, "keys": [[round(a * tmax, 4), v] for a, v in k]}
        psr = comps.get("ParticleSystemRenderer")
        if "ParticleSystem" in comps and psr is not None:
            node["particles"] = self._particles(comps["ParticleSystem"], psr, scale, fallback_material)
        elif "LineRenderer" in comps:
            node["line"] = self._line(comps["LineRenderer"], scale, fallback_material)
        elif "TrailRenderer" in comps:
            node["trail"] = self._trail(comps["TrailRenderer"], scale, fallback_material)
        elif "MeshRenderer" in comps and "MeshFilter" in comps:
            mesh = self._mesh_data(comps["MeshFilter"], comps["MeshFilter"].read_typetree().get("m_Mesh"))
            mat, _ = self._renderer_material(comps["MeshRenderer"], fallback_material, mesh)
            if mat and not mat.get("skip"):
                ext = mat.get("mesh_size") or (mesh or {}).get("size") or [1, 1, 1]
                node["mesh"] = {"size": [round(x * scale, 4) for x in ext], "material": mat}
                if mesh and mesh.get("verts") is not None and len(mesh["verts"]):
                    # real min / max (scaled): beams are cylinders from the pivot forward, not centred on it
                    node["mesh"]["bounds"] = [[round(float(x) * scale, 4) for x in mesh["verts"].min(0)],
                                              [round(float(x) * scale, 4) for x in mesh["verts"].max(0)]]
        if "Light" in comps:
            lt = comps["Light"].read_typetree()
            if lt.get("m_Enabled", 1):
                c = lt.get("m_Color", {})
                light = {"color": _rgba(c), "range": round(float(lt.get("m_Range", 2.0)) * scale, 4),
                         "intensity": round(float(lt.get("m_Intensity", 1.0)), 4)}
                if "script:LightIntensityCurve" in comps:
                    t = comps["script:LightIntensityCurve"].read_typetree()
                    tmax = float(t.get("timeMax", 1.0) or 1.0)
                    k = curve(t.get("curve"), 9, 0.0, 1.0)
                    if k:
                        light["curve"] = [[round(a * tmax, 4), v] for a, v in k]
                        light["curve_t"] = tmax
                        light["loop"] = bool(t.get("loop", 0))
                node["light"] = light
        for child in tr.m_Children:
            try:
                node["children"].append(self._node(child.read().m_GameObject.read(), scale, False, fallback_material, is_root))
            except Exception:
                pass
        return node

    def _particles(self, ps_reader, psr, scale, fallback_material):
        t = ps_reader.read_typetree()
        im = t["InitialModule"]
        prt = psr.read_typetree()
        mode = RENDER_MODES.get(prt.get("m_RenderMode", 0), "billboard")
        mesh = None
        if mode == "mesh":
            mesh = self._mesh_data(psr, prt.get("m_Mesh")) or {"size": [1, 1, 1]}
        mat, _ = self._renderer_material(psr, fallback_material, mesh) if prt.get("m_Enabled", 1) else (None, None)
        em = t.get("EmissionModule", {})
        on = lambda mod: bool(t.get(mod, {}).get("enabled", 0))
        bursts = []
        if em.get("enabled", 1):
            for b in em.get("m_Bursts", []):
                bursts.append({"t": round(float(b.get("time", 0)), 4), "count": mm_range(mm(b.get("countCurve"), float(b.get("minCount", 1)))),
                               "cycles": int(b.get("cycleCount", 1) or 1), "interval": round(float(b.get("repeatInterval", 0.01) or 0.01), 4),
                               "probability": round(float(b.get("probability", 1.0)), 3)})
        shape = t.get("ShapeModule", {})
        sh = {"type": "point"}
        if shape.get("enabled", 0):
            radius = shape.get("radius")
            r = float(radius.get("value", 0)) if isinstance(radius, dict) else float(radius or 0)
            arc = shape.get("arc")
            sh = {"type": SHAPES.get(int(shape.get("type", 4)), "sphere"), "radius": round(r * scale, 4),
                  "angle": round(float(shape.get("angle", 25.0)), 3), "length": round(float(shape.get("length", 5.0)) * scale, 4),
                  "thickness": round(float(shape.get("radiusThickness", 1.0)), 3),
                  "arc": round(float(arc.get("value", 360) if isinstance(arc, dict) else arc or 360), 2),
                  "box": [round(float(shape.get("m_Scale", {}).get(k, 1)) * scale, 4) for k in "xyz"],
                  "pos": [round(float(shape.get("m_Position", {}).get(k, 0)) * scale, 4) for k in "xyz"],
                  "euler": [round(float(shape.get("m_Rotation", {}).get(k, 0)), 3) for k in "xyz"],
                  "random_dir": round(float(shape.get("randomDirectionAmount", 0)), 3),
                  "spherical_dir": round(float(shape.get("sphericalDirectionAmount", 0)), 3),
                  "volume": int(shape.get("type", 4)) in (0, 2, 5, 8),
                  "edge": int(shape.get("type", 4)) in (1, 3, 7, 9, 11, 15, 16)}
            if sh["type"] == "mesh":
                ext = self._mesh_extent(ps_reader, shape.get("m_Mesh")) or [1, 1, 1]
                sh["box"] = [round(x * scale * float(shape.get("m_Scale", {}).get(k, 1)), 4) for x, k in zip(ext, "xyz")]
        p = {"duration": round(float(t.get("lengthInSec", 1.0)), 4), "loop": bool(t.get("looping", 0)), "prewarm": bool(t.get("prewarm", 0)),
             "delay": mm(t.get("startDelay")), "space": "world" if int(im.get("simulationSpace", t.get("simulationSpace", 0)) or 0) == 1 else "local",
             "speed_scale": round(float(t.get("simulationSpeed", 1.0) or 1.0), 4),
             "lifetime": mm(im.get("startLifetime"), 1.0), "speed": _scaled(mm(im.get("startSpeed")), scale),
             "size": _scaled(mm(im.get("startSize"), 1.0), scale), "rotation": _deg(mm(im.get("startRotation"))),
             "color": mmg(im.get("startColor")), "gravity": mm(im.get("gravityModifier")), "max": int(im.get("maxNumParticles", 1000)),
             "rate": mm(em.get("rateOverTime")) if em.get("enabled", 1) else {"c": 0.0},
             "rate_distance": mm(em.get("rateOverDistance")) if em.get("enabled", 1) else {"c": 0.0},
             "bursts": bursts, "shape": sh, "render": {"mode": mode, "length_scale": round(float(prt.get("m_LengthScale", 2.0)), 3),
                                                       "velocity_scale": round(float(prt.get("m_VelocityScale", 0.0)), 3),
                                                       "max_size": round(float(prt.get("m_MaxParticleSize", 0.5)), 3),
                                                       "align": int(prt.get("m_RenderAlignment", 0))},
             "material": mat}
        if im.get("size3D"):
            p["size_y"] = _scaled(mm(im.get("startSizeY"), 1.0), scale)
        if on("VelocityModule"):
            v = t["VelocityModule"]
            p["velocity"] = {"xyz": [_scaled(mm(v.get(a)), scale) for a in ("x", "y", "z")], "space": "world" if v.get("inWorldSpace") else "local",
                             "orbital": [_deg(mm(v.get(a))) for a in ("orbitalX", "orbitalY", "orbitalZ")] if "orbitalX" in v else None,
                             "radial": _scaled(mm(v.get("radial")), scale) if "radial" in v else None,
                             "speed_mod": mm(v.get("speedModifier"), 1.0) if "speedModifier" in v else None}
        if on("ClampVelocityModule"):
            v = t["ClampVelocityModule"]
            p["limit"] = {"speed": _scaled(mm(v.get("magnitude")), scale), "dampen": round(float(v.get("dampen", 0)), 4), "drag": mm(v.get("drag"))}
        if on("ForceModule"):
            v = t["ForceModule"]
            p["force"] = {"xyz": [_scaled(mm(v.get(a)), scale) for a in ("x", "y", "z")], "space": "world" if v.get("inWorldSpace") else "local"}
        if on("ColorModule"):
            p["color_life"] = mmg(t["ColorModule"].get("gradient"))
        if on("SizeModule"):
            p["size_life"] = mm(t["SizeModule"].get("curve"), 1.0)
        if on("RotationModule"):
            p["spin"] = _deg(mm(t["RotationModule"].get("curve")))
        if on("UVModule"):
            uv = t["UVModule"]
            tx, ty = int(uv.get("tilesX", 1)), int(uv.get("tilesY", 1))
            if tx * ty > 1:
                row = uv.get("animationType", 0) == 1
                p["sheet"] = {"tiles": [tx, ty], "frames": tx if row else tx * ty, "row": row, "random_row": bool(uv.get("randomRow", 0)),
                              "cycles": float(uv.get("cycles", 1) or 1), "frame": mm(uv.get("frameOverTime"), 1.0),
                              "start": mm(uv.get("startFrame"))}
        if on("NoiseModule"):
            n = t["NoiseModule"]
            p["noise"] = {"strength": _scaled(mm(n.get("strength")), scale), "frequency": round(float(n.get("frequency", 0.5)), 4)}
        if on("TrailModule"):
            p["trail"] = {"ratio": round(float(t["TrailModule"].get("ratio", 1.0)), 3), "lifetime": mm(t["TrailModule"].get("lifetime"))}
        return p

    def _line(self, reader, scale, fallback_material):
        lr = reader.read_typetree()
        prm = lr.get("m_Parameters", {})
        mat, _ = self._renderer_material(reader, fallback_material)
        pts = [[round(float(v["x"]), 4), round(float(v["y"]), 4), round(float(v["z"]), 4)] for v in lr.get("m_Positions", [])]
        width = float(prm.get("widthMultiplier", 1.0)) * max([k["value"] for k in prm.get("widthCurve", {}).get("m_Curve", [])] + [0.0001])
        return {"points": pts, "world": bool(lr.get("m_UseWorldSpace", 1)), "width": round(width * scale, 4),
                "width_curve": curve(prm.get("widthCurve"), 5), "color": gradient(prm.get("colorGradient", {})),
                "texture_mode": int(prm.get("textureMode", 0)), "material": mat}

    def _trail(self, reader, scale, fallback_material):
        tr = reader.read_typetree()
        prm = tr.get("m_Parameters", {})
        mat, _ = self._renderer_material(reader, fallback_material)
        width = float(prm.get("widthMultiplier", 1.0)) * max([k["value"] for k in prm.get("widthCurve", {}).get("m_Curve", [])] + [0.0001])
        return {"time": round(float(tr.get("m_Time", 0.3)), 4), "width": round(width * scale, 4), "width_curve": curve(prm.get("widthCurve"), 5),
                "color": gradient(prm.get("colorGradient", {})), "min_vertex": round(float(tr.get("m_MinVertexDistance", 0.1)) * scale, 4),
                "material": mat}


def _scaled(v, k):
    if "c" in v:
        return {"c": round(v["c"] * k, 5)}
    if "r" in v:
        return {"r": [round(x * k, 5) for x in v["r"]]}
    return {**v, "s": round(v["s"] * k, 5)}


def _deg(v):
    return _scaled(v, 180.0 / math.pi)


def _euler_zxy(q):
    """Unity quaternion -> Unity euler degrees (x, y, z; applied Z, then X, then Y)."""
    x, y, z, w = q
    m = u.quat_to_mat((x, y, z, w))
    sx = -m[1][2]
    ex = math.degrees(math.asin(max(-1.0, min(1.0, sx))))
    if abs(sx) < 0.9999:
        ey = math.degrees(math.atan2(m[0][2], m[2][2]))
        ez = math.degrees(math.atan2(m[1][0], m[1][1]))
    else:
        ey = math.degrees(math.atan2(-m[2][0], m[0][0]))
        ez = 0.0
    return ex, ey, ez


def _builtin_mesh(owner, ptr):
    """Unity's built-in meshes ("Library/unity default resources", in no game bundle: they resolved to nothing and baked
    as 1 m spheres - Golem muzzle rings / smoke beams are Quads). Geometry as Unity builds them; Sphere / Capsule / Cube
    keep only their extent (the round shell bake fits them)."""
    try:
        fid, pid = ptr.get("m_FileID", 0), ptr.get("m_PathID", 0)
        if not fid or not owner.assets_file.externals[fid - 1].path.endswith("unity default resources"):
            return None
    except Exception:
        return None
    out = {"id": f"builtin{pid}", "verts": None, "uv": None, "tris": ()}
    if pid == 10210:    # Quad: 1 x 1 in XY facing -Z
        out["verts"] = np.array([(-.5, -.5, 0), (.5, -.5, 0), (-.5, .5, 0), (.5, .5, 0)], np.float32)
        out["uv"] = np.array([(0, 0), (1, 0), (0, 1), (1, 1)], np.float32)
        out["tris"] = np.array([(0, 3, 1), (3, 0, 2)], np.int32)
        out["size"] = [1.0, 1.0, 0.0]
    elif pid == 10209:  # Plane: 10 x 10 in XZ, 10 x 10 quads
        g = np.linspace(-5, 5, 11, dtype=np.float32)
        xx, zz = np.meshgrid(g, g)
        out["verts"] = np.c_[xx.ravel(), np.zeros(121, np.float32), zz.ravel()]
        out["uv"] = np.c_[1 - (xx.ravel() + 5) / 10, 1 - (zz.ravel() + 5) / 10].astype(np.float32)
        out["tris"] = np.array([t for r in range(10) for c in range(10) for t in
                                ((r * 11 + c, (r + 1) * 11 + c, r * 11 + c + 1), (r * 11 + c + 1, (r + 1) * 11 + c, (r + 1) * 11 + c + 1))], np.int32)
        out["size"] = [10.0, 0.0, 10.0]
    elif pid == 10206:  # Cylinder: radius .5, height 2 along Y (wall only: the caps are hidden from the side)
        n = 20
        a = np.repeat(np.linspace(0, 2 * np.pi, n + 1), 2)
        y = np.tile([-1.0, 1.0], n + 1)
        out["verts"] = np.c_[.5 * np.cos(a), y, .5 * np.sin(a)].astype(np.float32)
        out["uv"] = np.c_[np.repeat(np.linspace(0, 1, n + 1), 2), (y + 1) / 2].astype(np.float32)
        out["tris"] = np.array([t for i in range(n) for t in ((2 * i, 2 * i + 1, 2 * i + 2), (2 * i + 1, 2 * i + 3, 2 * i + 2))], np.int32)
        out["size"] = [1.0, 2.0, 1.0]
    elif pid == 10208:  # Capsule
        out["size"] = [1.0, 2.0, 1.0]
    else:               # Sphere 10207, Cube 10202 and anything unknown: a 1 m body
        out["size"] = [1.0, 1.0, 1.0]
    return out


def _raster_mesh(rgb, a, mesh, tiling=(1, 1), res=MAX_TEX):
    """Draw the mesh's triangles, textured through UV0 with the baked material (rgb, a), orthographically along its
    thinnest axis into a square sprite centred on the mesh origin (the particle pivot). Returns (rgb, a, extent): the
    extent is origin-centred (2 x the farthest vertex per axis) so the sprite's width is the mesh's real span.
    Image layout matches fxr_build.mjs' flat billboards: Z-thin -> columns +X, rows -Y; Y-thin -> columns +X, rows -Z;
    X-thin -> columns +Z, rows -Y. Overlapping triangles keep the strongest texel."""
    v, uv, tris = mesh["verts"].copy(), mesh["uv"], mesh["tris"]
    flat = int(np.argmin(mesh["size"]))
    cu, cv = {2: (0, 1), 1: (0, 2), 0: (2, 1)}[flat]

    def area(a0, a1):  # summed triangle area projected onto the (a0, a1) plane
        p, q, r = v[tris[:, 0]], v[tris[:, 1]], v[tris[:, 2]]
        return float(np.abs((q[:, a0] - p[:, a0]) * (r[:, a1] - p[:, a1]) - (r[:, a0] - p[:, a0]) * (q[:, a1] - p[:, a1])).sum())
    if area(cu, cv) < 0.25 * max(area(0, 1), area(0, 2), area(1, 2)):
        # open band / cylinder wall around the thin axis (swing trails: edge-on, nothing to see along it): unrolled
        # into an annulus in that plane, the axial offset becoming radial, which is what the band shows obliquely
        rho = np.hypot(v[:, cu], v[:, cv])
        k = (rho + v[:, flat]) / np.maximum(rho, 1e-6)
        v[:, cu] *= k
        v[:, cv] *= k
        v[:, flat] = 0
    span = 2 * np.abs(v).max(axis=0)
    half = max(1e-4, float(max(span[cu], span[cv])) / 2)
    px = (v[:, cu] / half * 0.5 + 0.5) * (res - 1)
    py = (0.5 - v[:, cv] / half * 0.5) * (res - 1)
    th, tw = a.shape
    out_rgb = np.zeros((res, res, 3), np.float32)
    out_a = np.zeros((res, res), np.float32)
    for i0, i1, i2 in tris:
        x0, y0, x1, y1, x2, y2 = px[i0], py[i0], px[i1], py[i1], px[i2], py[i2]
        den = (y1 - y2) * (x0 - x2) + (x2 - x1) * (y0 - y2)
        if abs(den) < 1e-9:
            continue
        lo_x, hi_x = int(max(0, np.floor(min(x0, x1, x2)))), int(min(res - 1, np.ceil(max(x0, x1, x2))))
        lo_y, hi_y = int(max(0, np.floor(min(y0, y1, y2)))), int(min(res - 1, np.ceil(max(y0, y1, y2))))
        if hi_x < lo_x or hi_y < lo_y:
            continue
        yy, xx = np.mgrid[lo_y:hi_y + 1, lo_x:hi_x + 1].astype(np.float32)
        w0 = ((y1 - y2) * (xx - x2) + (x2 - x1) * (yy - y2)) / den
        w1 = ((y2 - y0) * (xx - x2) + (x0 - x2) * (yy - y2)) / den
        w2 = 1 - w0 - w1
        inside = (w0 >= -1e-3) & (w1 >= -1e-3) & (w2 >= -1e-3)
        if not inside.any():
            continue
        u_ = (w0 * uv[i0, 0] + w1 * uv[i1, 0] + w2 * uv[i2, 0]) * tiling[0]
        v_ = (w0 * uv[i0, 1] + w1 * uv[i1, 1] + w2 * uv[i2, 1]) * tiling[1]
        tx = np.clip((np.mod(u_, 1.0) * tw).astype(int), 0, tw - 1)
        ty = np.clip(((1 - np.mod(v_, 1.0)) * th).astype(int), 0, th - 1)  # Unity UV origin bottom-left
        sa = np.where(inside, a[ty, tx], 0)
        sub_rgb = out_rgb[lo_y:hi_y + 1, lo_x:hi_x + 1]
        sub_a = out_a[lo_y:hi_y + 1, lo_x:hi_x + 1]
        stronger = sa > sub_a
        sub_rgb[stronger] = rgb[ty, tx][stronger]
        sub_a[stronger] = sa[stronger]
    extent = [float(x) for x in span]
    extent[flat] = min(extent[flat], float(mesh["size"][flat]))
    return out_rgb, out_a, extent


def _mesh_sprite(rgb, a, size):
    """Mesh-mode particles (rock debris): no mesh effects in the target, so the particle becomes a shaded chunk sprite
    with the material's texture (rough rounded outline, lit from the upper left)."""
    h, w = a.shape
    yy, xx = np.mgrid[-1:1:h * 1j, -1:1:w * 1j]
    ang = np.arctan2(yy, xx)
    edge = 0.74 + 0.11 * np.sin(ang * 5 + 1.3) + 0.06 * np.sin(ang * 9 + 0.4)
    r = np.hypot(xx, yy)
    mask = np.clip((edge - r) * 14, 0, 1)
    nz = np.sqrt(np.clip(1 - (r / np.maximum(edge, 1e-3)) ** 2, 0, 1))
    shade = np.clip(0.35 + 0.65 * (nz * 0.7 + (-xx * 0.35 - yy * 0.45)), 0.15, 1.1)
    return np.clip(rgb * shade[..., None], 0, 1), mask * (1.0 if a.max() <= 0 else np.clip(a + 0.6, 0, 1))
