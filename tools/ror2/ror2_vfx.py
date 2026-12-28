"""Risk of Rain 2 visual effects of one character -> extracted/ror2/<key>/vfx/ for the Boss Lab effect renderer.

    tools/.venv/Scripts/python.exe tools/ror2/ror2_vfx.py <roster key>...

Every effect prefab the character's entity states reference (gameplay.json configs: effectPrefab, laserPrefab,
tracerEffectPrefab, chargeVfxPrefab, hitEffectPrefab, ...; projectiles -> ProjectileController ghost + impact effects)
is read from the installed Addressables bundles and reduced to layers the DLL draws in the game's view:
  sprite  ParticleSystem (+ ParticleSystemRenderer): start size/lifetime/speed/colour, count, shape radius, size over
          life, stretched or billboard; mesh-mode particles and MeshRenderers become sprites of the mesh's size
  line    LineRenderer (lasers, aim lines): width, colour
  trail   TrailRenderer: width, time, colour
  glow    Light: colour and range (soft radial sprite)
Materials are baked to RGBA sprites (<=128 px .etdi + .png preview): RoR2's 'Cloud Remap' shaders map the main
texture's intensity through _RemapTex and tint (_TintColor x _Boost); additive materials (_DstBlend = One) become
alpha = brightness so the overlay's alpha blending reads like additive light. Sizes are RoR2 metres; the builder
scales them with the character.
Writes effects.json {"effects": {name: {"layers": [...], "duration": s}}, "projectiles": {name: {...}}} (Boss Lab overlay:
beams to the live target, Clay Dunestrider legs) and fx_ir.json + fxtex/ (unity_fx effect IR of the same prefabs, full
particle data, <= 256 px textures) for the native FXR conversion (ror2_fxr.py).
"""
import glob
import json
import math
from pathlib import Path
import struct
import sys

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import ror2_unity as u  # noqa: E402
import ror2_catalog  # noqa: E402
import unity_fx  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "extracted/ror2"
CAB_INDEX = OUT / "cab_index.json"
EFFECT_FIELDS = ("prefab", "effect", "vfx", "tracer", "laser", "muzzle", "flash", "explosion", "impact", "trail", "indicator")


def cab_index():
    """{CAB name (lower case): bundle file} over every installed bundle (cached; ~35 s once). Rebuilt when a bundle it
    names is gone: game updates rename every bundle, and stale names silently lost cross-bundle textures (2026-10-22)."""
    if CAB_INDEX.exists():
        cached = json.loads(CAB_INDEX.read_text())
        if all((u.AA / b).exists() for b in set(cached.values())):
            return cached
    import UnityPy
    out = {}
    for p in sorted(glob.glob(str(u.AA / "*.bundle"))):
        try:
            env = UnityPy.load(p)
        except Exception:
            continue
        for f in env.files.values():
            for name in getattr(f, "files", {}):
                out[name.lower()] = Path(p).name
    CAB_INDEX.write_text(json.dumps(out))
    return out


class Loader:
    """One UnityPy environment that loads bundles on demand (prefab bundle first, then whatever PPtrs need)."""

    def __init__(self):
        import UnityPy
        self.env = UnityPy.Environment()
        self.loaded = set()
        self.cabs = cab_index()
        for p in glob.glob(str(u.AA / "calmwater_monoscripts_*.bundle")):  # MonoBehaviour typetrees
            self.load(Path(p).name)

    def load(self, bundle):
        if bundle in self.loaded or not (u.AA / bundle).exists():
            return
        self.loaded.add(bundle)
        self.env.load_file(str(u.AA / bundle))

    def files(self):
        for f in self.env.files.values():
            for name, sub in getattr(f, "files", {}).items():
                yield name.lower(), sub

    def deref(self, owner, ptr):
        """Object reader of a PPtr (dict or UnityPy PPtr) seen from `owner` (an object reader), or None."""
        if ptr is None:
            return None
        fid = ptr["m_FileID"] if isinstance(ptr, dict) else ptr.m_FileID
        pid = ptr["m_PathID"] if isinstance(ptr, dict) else ptr.m_PathID
        if not pid:
            return None
        af = owner.assets_file
        try:
            if fid == 0:
                return af.objects.get(pid)
            ext = af.externals[fid - 1].path.split("/")[-1].lower()
        except Exception:
            return None
        for attempt in range(2):
            for name, sub in self.files():
                if name == ext and hasattr(sub, "objects"):
                    return sub.objects.get(pid)
            if attempt == 0 and ext in self.cabs:
                self.load(self.cabs[ext])
        return None

    def prefab(self, name):
        """Root GameObject reader of the Addressables prefab named `name` (loads its bundles), or None."""
        paths = [p for p in ror2_catalog._load()["deps"] if p.endswith("/" + name + ".prefab")]
        for path in paths[:2]:
            for bundle in ror2_catalog.bundle_of(path)[:40]:
                if "prefab" not in bundle and "assets_all" not in bundle:
                    continue
                self.load(bundle)
                found = self.find(name)
                if found is not None:
                    return found
        return self.find(name)

    def material(self, name):
        """Material reader by asset name (Addressables), or None."""
        for o in self.env.objects:
            if o.type.name == "Material" and o.peek_name() == name:
                return o
        for path in [p for p in ror2_catalog._load()["deps"] if p.endswith("/" + name + ".mat")][:1]:
            for bundle in ror2_catalog.bundle_of(path)[:40]:
                if "assets_all" in bundle:
                    self.load(bundle)
        return next((o for o in self.env.objects if o.type.name == "Material" and o.peek_name() == name), None)

    def find(self, name):
        for o in self.env.objects:
            if o.type.name == "GameObject" and o.peek_name() == name:
                go = o.read()
                tc = u.component(go, "Transform")
                if tc is not None and tc.read().m_Father.m_PathID == 0:
                    return o
        return None


# ------------------------------------------------------------------------------------------------- materials

def _props(mat):
    t = mat.read_typetree()
    sp = t["m_SavedProperties"]
    tex = {k: v["m_Texture"] for k, v in sp["m_TexEnvs"]}
    floats = dict(sp["m_Floats"])
    colors = {k: (c["r"], c["g"], c["b"], c["a"]) for k, c in sp["m_Colors"]}
    return t["m_Name"], tex, floats, colors


def _image(loader, mat, ptr):
    reader = loader.deref(mat, ptr) if ptr else None
    if reader is None or reader.type.name != "Texture2D":
        return None
    try:
        return reader.read().image.convert("RGBA")
    except Exception:
        return None


def bake_material(loader, mat, out_dir, baked, chunk=False):
    """Material reader -> sprite file name (cached by material name) or None. chunk: the particles are meshes (rock
    debris) - a tiling surface texture becomes a rough round chunk instead of a square."""
    name, tex, floats, colors = _props(mat)
    if "distortion" in name.lower():  # screen refraction: nothing to draw as a sprite
        return None
    if chunk:
        name = name + "#chunk"
    if name in baked:
        return baked[name]
    from PIL import Image
    main = None
    for slot in ("_MainTex", "_Cloud1Tex", "_BaseTex", "_MaskTex"):
        main = _image(loader, mat, tex.get(slot))
        if main is not None:
            break
    remap = _image(loader, mat, tex.get("_RemapTex"))
    tint = np.array(colors.get("_TintColor", colors.get("_Color", (1, 1, 1, 1))), dtype=np.float32)
    boost = float(floats.get("_Boost", 1.0)) or 1.0
    alpha_boost = float(floats.get("_AlphaBoost", 1.0)) or 1.0
    additive = floats.get("_DstBlend", 10) == 1
    if main is None:  # untextured: soft round sprite
        r = np.linspace(-1, 1, 64)
        d = np.clip(1 - np.sqrt(r[None, :] ** 2 + r[:, None] ** 2), 0, 1) ** 1.5
        main = Image.fromarray((np.dstack([d, d, d, d]) * 255).astype(np.uint8), "RGBA")
    main.thumbnail((128, 128))
    m = np.asarray(main, dtype=np.float32) / 255.0
    lum = m[..., :3].max(axis=2) * m[..., 3]
    stems = []
    stem = "".join(c if c.isalnum() else "_" for c in name)[:48]
    stages = (1.0, 0.7, 0.45, 0.25) if remap is not None else (1.0,)
    opaque_glow = None
    emission = np.array(colors.get("_EmissionColor", (0, 0, 0, 1))[:3], dtype=np.float32)
    if remap is None and not additive and floats.get("_ZWrite", 0) == 1 and emission.max() > 0.2:
        opaque_glow = np.clip(emission / emission.max(), 0, 1)
        tint, boost = np.ones(4, np.float32), 1.0
    for k, stage in enumerate(stages):
        if remap is not None:
            # Cloud Remap: the ramp lookup is the texture intensity x the particle's fading alpha, so RoR2 fire runs
            # yellow -> orange -> dark red as it dies; bake that ramp at a few points of a particle's life.
            ramp = np.asarray(remap.convert("RGBA").resize((256, max(1, remap.height))), dtype=np.float32) / 255.0
            row = ramp[ramp.shape[0] // 2]
            idx = np.clip((lum * stage * 255).astype(int), 0, 255)
            rgb = row[idx][..., :3]
            a = row[idx][..., 3] * np.clip(lum * alpha_boost, 0, 1) * (0.35 + 0.65 * stage)
        elif opaque_glow is not None:
            # opaque emissive cloud (Magma Worm fire blobs): dark crust glowing with _EmissionColor, alpha-clipped
            k_ = np.clip(lum, 0, 1)[..., None] ** 0.8
            rgb = np.array([0.12, 0.03, 0.01], np.float32) * (1 - k_) + opaque_glow * k_
            a = (lum > float(floats.get("_Cutoff", 0.15))).astype(np.float32) * np.clip(lum * 4, 0, 1)
        else:
            rgb = m[..., :3]
            a = m[..., 3] if not additive else lum
        if chunk and remap is None:
            h_, w_ = a.shape
            yy, xx = np.mgrid[-1:1:h_ * 1j, -1:1:w_ * 1j]
            ang = np.arctan2(yy, xx)
            edge = 0.72 + 0.12 * np.sin(ang * 5 + 1.3) + 0.06 * np.sin(ang * 9)
            a = a * np.clip((edge - np.hypot(xx, yy)) * 12, 0, 1)
        stems.append(_write_sprite(rgb, a, tint, boost, additive, out_dir, f"{stem}_s{k}" if len(stages) > 1 else stem))
    baked[name] = stems[0] if len(stems) == 1 else stems
    return baked[name]


def _write_sprite(rgb, a, tint, boost, additive, out_dir, stem):
    from PIL import Image
    rgb = rgb * tint[:3] * boost
    a = np.clip(a * tint[3], 0, 1)
    if additive:  # brightness becomes coverage: alpha-blended over the scene it reads like added light
        bright = np.clip(rgb.max(axis=2) * a, 0, 1)
        rgb = np.where(bright[..., None] > 1e-4, rgb * a[..., None] / np.maximum(bright[..., None], 1e-4), 0)
        a = bright
    rgba = np.dstack([np.clip(rgb, 0, 1), a])
    img = (rgba * 255).astype(np.uint8)
    h, w = img.shape[:2]
    (out_dir / f"{stem}.etdi").write_bytes(b"ETDI" + struct.pack("<II", w, h) + img.tobytes())
    Image.fromarray(img, "RGBA").save(out_dir / f"{stem}.png")
    return f"{stem}.etdi"


# ------------------------------------------------------------------------------------------------- effects

def _mm(v, default=0.0):
    """MinMaxCurve -> representative scalar (constant, or the mean of 'random between two constants')."""
    if not isinstance(v, dict):
        return float(v) if isinstance(v, (int, float)) else default
    state = v.get("minMaxState", 0)
    s = float(v.get("scalar", default))
    if state == 3:
        return (s + float(v.get("minScalar", s))) / 2
    return s


def _color(c):
    if not isinstance(c, dict):
        return [1, 1, 1, 1]
    if "maxColor" in c:
        state = c.get("minMaxState", 0)
        mx, mn = c["maxColor"], c.get("minColor", c["maxColor"])
        if state == 1 or state == 2:  # gradient(s): the first key colour
            g = c.get("maxGradient", {})
            if "key0" in g:
                k = g["key0"]
                return [k["r"], k["g"], k["b"], k["a"]]
        return [(mx[k] + (mn[k] if state == 3 else mx[k])) / 2 for k in ("r", "g", "b", "a")]
    return [c.get("r", 1), c.get("g", 1), c.get("b", 1), c.get("a", 1)]


def _curve_end(curve):
    """Last/first value ratio of an AnimationCurve inside a MinMaxCurve (size over lifetime)."""
    try:
        keys = curve["maxCurve"]["m_Curve"]
        first, last = keys[0]["value"], keys[-1]["value"]
        peak = max(k["value"] for k in keys)
        return float(first), float(last), float(peak)
    except Exception:
        return 1.0, 1.0, 1.0


def _gradient(g):
    """Unity Gradient -> [(t, r, g, b, a)] at the union of its colour and alpha key times."""
    try:
        nc, na = g.get("m_NumColorKeys", 2), g.get("m_NumAlphaKeys", 2)
        ck = [(g[f"ctime{i}"] / 65535, g[f"key{i}"]) for i in range(nc)]
        ak = [(g[f"atime{i}"] / 65535, g[f"key{i}"]["a"]) for i in range(na)]
    except Exception:
        return []
    def at(keys, t, pick):
        if t <= keys[0][0]:
            return pick(keys[0][1])
        for (t0, v0), (t1, v1) in zip(keys, keys[1:]):
            if t <= t1:
                f = (t - t0) / max(1e-6, t1 - t0)
                a, b = pick(v0), pick(v1)
                return [x + (y - x) * f for x, y in zip(a, b)] if isinstance(a, list) else a + (b - a) * f
        return pick(keys[-1][1])
    times = sorted({round(t, 3) for t, _ in ck} | {round(t, 3) for t, _ in ak} | {0.0, 1.0})
    return [[t, *[round(v, 3) for v in at(ck, t, lambda c: [c["r"], c["g"], c["b"]])], round(at(ak, t, lambda a: a), 3)] for t in times]


def _curve_samples(mm, n=8):
    """MinMaxCurve (curve mode) -> n samples over [0, 1], normalised to its peak."""
    try:
        keys = mm["maxCurve"]["m_Curve"]
        if not keys:
            return []
        vals = []
        for i in range(n):
            t = i / (n - 1)
            if t <= keys[0]["time"]:
                vals.append(keys[0]["value"]); continue
            for a, b in zip(keys, keys[1:]):
                if t <= b["time"]:
                    f = (t - a["time"]) / max(1e-6, b["time"] - a["time"])
                    vals.append(a["value"] + (b["value"] - a["value"]) * f); break
            else:
                vals.append(keys[-1]["value"])
        peak = max(abs(v) for v in vals) or 1.0
        return [round(v / peak, 3) for v in vals]
    except Exception:
        return []


def effect(loader, root, out_dir, baked, material=None):
    """Effect prefab (root GameObject reader, or a GameObject) -> {"layers": [...], "duration": s}."""
    layers = []
    root_go = root.read() if type(root).__name__ == "ObjectReader" else root

    def visit(go, parent_scale, parent_pos, is_root=False):
        if not go.m_IsActive:
            return
        tr = u.transform(go)
        s = tr.m_LocalScale
        scale = parent_scale * float(np.cbrt(abs(s.x * s.y * s.z)) or 1.0)
        p = tr.m_LocalPosition
        pos = parent_pos + (np.zeros(3) if is_root else np.array([p.x, p.y, p.z]) * parent_scale)  # the root sits at the spawn point
        comps = {}
        for ptr in u.components(go):
            try:
                r = ptr.deref()
                comps.setdefault(r.type.name, r)
            except Exception:
                pass
        mat_tex, mat_stages = None, []
        renderer = comps.get("ParticleSystemRenderer") or comps.get("LineRenderer") or comps.get("TrailRenderer") or comps.get("MeshRenderer")
        if renderer is not None:
            rt = renderer.read_typetree()
            if rt.get("m_Enabled", 1):
                for mp in (rt.get("m_Materials") or [{"m_FileID": 0, "m_PathID": 0}])[:1]:  # empty list: the skin assigns it
                    mat = (loader.deref(renderer, mp) if mp.get("m_PathID") else None) or (loader.material(material) if material else None)
                    if mat is not None and mat.type.name == "Material":
                        try:
                            mesh_mode = "ParticleSystemRenderer" in comps and rt.get("m_RenderMode", 0) == 4
                            mat_tex = bake_material(loader, mat, out_dir, baked, chunk=mesh_mode)
                            if isinstance(mat_tex, list):  # Cloud Remap life stages
                                mat_stages, mat_tex = mat_tex, mat_tex[0]
                        except Exception as e:  # one bad material never loses the whole effect
                            print(f"  material skipped: {e}")
            else:
                renderer = None
        offset = [round(float(x), 3) for x in pos]
        if "ParticleSystem" in comps and comps.get("ParticleSystemRenderer") is not None and mat_tex:
            t = comps["ParticleSystem"].read_typetree()
            im = t["InitialModule"]
            em = t.get("EmissionModule", {})
            rate = _mm(em.get("rateOverTime"), 0.0) if em.get("enabled", 1) else 0.0
            bursts = sum(_mm(b.get("countCurve"), b.get("minCount", 1)) for b in em.get("m_Bursts", [])) if em.get("enabled", 1) else 0
            duration = float(t.get("lengthInSec", 1.0))
            count = int(min(im.get("maxNumParticles", 1), max(1, round(bursts + rate * min(duration, 2.0)))))
            shape = t.get("ShapeModule", {})
            radius = float(_mm(shape.get("radius", {}).get("value") if isinstance(shape.get("radius"), dict) else shape.get("radius"), 0.0)) if shape.get("enabled", 0) else 0.0
            size_mod = t.get("SizeModule", {})
            first, last, peak = _curve_end(size_mod.get("curve", {})) if size_mod.get("enabled", 0) else (1.0, 1.0, 1.0)
            prt = comps["ParticleSystemRenderer"].read_typetree()
            vel = t.get("VelocityModule", {})
            drift = [_mm(vel.get(a), 0.0) for a in ("x", "y", "z")] if vel.get("enabled", 0) else [0.0, 0.0, 0.0]
            drift[1] -= 9.81 * _mm(im.get("gravityModifier"), 0.0) * 0.5  # mean of the gravity drift over a lifetime
            uv = t.get("UVModule", {})
            sheet = {}
            if uv.get("enabled", 0) and (uv.get("tilesX", 1) > 1 or uv.get("tilesY", 1) > 1):
                tx, ty = int(uv.get("tilesX", 1)), int(uv.get("tilesY", 1))
                rows = uv.get("animationType", 0) == 1 and not uv.get("randomRow", 0)
                sheet = {"tiles": [tx, ty], "frames": tx if rows else tx * ty, "cycles": float(uv.get("cycles", 1) or 1)}
            cm = t.get("ColorModule", {})
            colors = _gradient(cm.get("gradient", {}).get("maxGradient", {})) if cm.get("enabled", 0) else []
            sizes = _curve_samples(size_mod.get("curve", {})) if size_mod.get("enabled", 0) else []
            rm = t.get("RotationModule", {})
            spin = math.degrees(_mm(rm.get("curve"), 0.0)) if rm.get("enabled", 0) else 0.0
            srot = im.get("startRotation", {})
            rot = [math.degrees(float(srot.get("minScalar", 0))), math.degrees(float(srot.get("scalar", 0)))] if srot.get("minMaxState", 0) == 3 else [math.degrees(float(srot.get("scalar", 0)))] * 2
            if rot == [0.0, 0.0]:
                rot = [0.0, 360.0]
            layers.append({**sheet, "colors": colors, "sizes": sizes, "spin": round(spin, 2), "rot": [round(r, 1) for r in rot],
                           "continuous": rate > 0,
                           "stages": mat_stages,
                           "kind": "sprite", "tex": mat_tex, "color": [round(float(c), 3) for c in _color(im.get("startColor"))],
                           "size": round(_mm(im.get("startSize"), 1.0) * scale, 3), "life": round(max(0.02, _mm(im.get("startLifetime"), 1.0)), 3),
                           "speed": round(_mm(im.get("startSpeed"), 0.0) * scale, 3), "count": count, "radius": round(radius * scale, 3),
                           "delay": round(_mm(im.get("startDelay"), 0.0), 3), "duration": round(duration, 3), "loop": bool(t.get("looping", 0)),
                           "size_start": round(first / (peak or 1), 3), "size_end": round(last / (peak or 1), 3),
                           "stretch": prt.get("m_RenderMode", 0) == 1, "offset": offset, "name": go.m_Name,
                           "drift": [round(float(d) * scale, 3) for d in drift]})
        elif "LineRenderer" in comps and renderer is not None and mat_tex:
            prm = comps["LineRenderer"].read_typetree()["m_Parameters"]
            first, last, peak = 1.0, 1.0, 1.0
            try:
                keys = prm["widthCurve"]["m_Curve"]
                first = max(k["value"] for k in keys)
            except Exception:
                pass
            cg = prm.get("colorGradient", {})
            col = [cg.get("key0", {}).get(k, 1) for k in ("r", "g", "b", "a")] if "key0" in cg else [1, 1, 1, 1]
            layers.append({"kind": "line", "tex": mat_tex, "color": [round(float(c), 3) for c in col],
                           "width": round(float(prm.get("widthMultiplier", 1.0)) * first * scale, 4), "offset": offset, "name": go.m_Name})
        elif "TrailRenderer" in comps and renderer is not None and mat_tex:
            ttr = comps["TrailRenderer"].read_typetree()
            prm = ttr["m_Parameters"]
            cg = prm.get("colorGradient", {})
            col = [cg.get("key0", {}).get(k, 1) for k in ("r", "g", "b", "a")] if "key0" in cg else [1, 1, 1, 1]
            layers.append({"kind": "trail", "tex": mat_tex, "color": [round(float(c), 3) for c in col],
                           "width": round(float(prm.get("widthMultiplier", 1.0)) * scale, 4), "life": round(float(ttr.get("m_Time", 0.3)), 3),
                           "offset": offset, "name": go.m_Name})
        elif "MeshRenderer" in comps and renderer is not None and mat_tex:
            size = 1.0
            mf = comps.get("MeshFilter")
            if mf is not None:
                mesh = loader.deref(mf, mf.read_typetree()["m_Mesh"])
                if mesh is not None:
                    try:
                        e = mesh.read_typetree()["m_LocalAABB"]["m_Extent"]
                        size = 2 * max(e["x"], e["y"], e["z"])
                    except Exception:
                        pass
            layers.append({"kind": "sprite", "tex": mat_tex, "color": [1, 1, 1, 1], "size": round(size * scale, 3), "life": 0,
                           "speed": 0, "count": 1, "radius": 0, "delay": 0, "duration": 0, "loop": True, "size_start": 1, "size_end": 1,
                           "stretch": False, "offset": offset, "name": go.m_Name})
        if "Light" in comps:
            lt = comps["Light"].read_typetree()
            if lt.get("m_Enabled", 1):
                c = lt.get("m_Color", {})
                layers.append({"kind": "glow", "tex": "", "color": [c.get("r", 1), c.get("g", 1), c.get("b", 1), min(1.0, 0.35 * float(lt.get("m_Intensity", 1)))],
                               "size": round(float(lt.get("m_Range", 2.0)) * scale * 0.6, 3), "offset": offset, "name": go.m_Name})
        for child in tr.m_Children:
            try:
                visit(child.read().m_GameObject.read(), scale, pos)
            except Exception:
                pass

    visit(root_go, 1.0, np.zeros(3), True)
    duration = max([l.get("life", 0) + l.get("delay", 0) for l in layers] + [0.2])
    return {"layers": layers, "duration": round(min(duration, 6.0), 3)}


SOUND_SKIP = ("stop", "exit", "end")


def effect_sounds(go_reader, loader=None):
    """Wwise events an effect prefab plays when it spawns: EffectComponent.soundName (EffectManager.SpawnEffect plays it
    at the effect), plus Play_* strings on its other scripts (PlaySoundOnEnable / LoopSound / ShakeEmitter-style
    soundString fields). RoR2's hit / slam / muzzle sounds mostly live here, not on the entity states."""
    out = []
    try:
        root = go_reader.read()
    except Exception:
        return out
    for go, _ in u.walk(root):
        for ptr in u.components(go):
            try:
                r = ptr.deref()
                if r.type.name != "MonoBehaviour":
                    continue
                t = r.read_typetree()
            except Exception:
                continue
            for k, v in t.items():
                if isinstance(v, str) and v.startswith("Play_") and not any(w in k.lower() for w in SOUND_SKIP) and v not in out:
                    out.append(v)
            # Wwise AkEvent component (plays on its trigger, Start for effects): data.WwiseObjectReference -> the
            # WwiseEventReference asset whose objectName is the event
            data = t.get("data")
            ref = data.get("WwiseObjectReference") if isinstance(data, dict) else None
            if ref and loader is not None:
                try:
                    obj = loader.deref(r, ref)
                    name = obj.read_typetree().get("objectName") if obj is not None else None
                except Exception:
                    name = None
                if isinstance(name, str) and name.startswith("Play_") and name not in out:
                    out.append(name)
    return out


def network_sound(loader, name):
    """eventName of a NetworkSoundEventDef asset (OverlapAttack.impactSound / BulletAttack hit sounds), or None."""
    def scan():
        for o in loader.env.objects:
            if o.type.name == "MonoBehaviour" and o.peek_name() == name:
                try:
                    ev = o.read_typetree().get("eventName")
                except Exception:
                    ev = None
                if isinstance(ev, str) and ev:
                    return ev
        return None
    ev = scan()
    if ev:
        return ev
    for path in [p for p in ror2_catalog._load()["deps"] if p.endswith("/" + name + ".asset")][:1]:
        for bundle in ror2_catalog.bundle_of(path)[:40]:
            loader.load(bundle)
    return scan()


def prefab_field(loader, owner, t, field):
    """Prefab a component field points at: the direct PPtr, or the Addressables address that newer RoR2 builds store
    instead (`<field>Address` / `<field>Reference` GUID; the 2025+ updates emptied e.g. ProjectileController.ghostPrefab)."""
    r = loader.deref(owner, t.get(field))
    if r is not None:
        return r
    for k in (field + "Address", field + "Reference"):
        guid = (t.get(k) or {}).get("m_AssetGUID")
        name = ror2_catalog.asset_name(guid) if guid else None
        go = loader.prefab(name) if name else None
        if go is not None:
            return go
    return None


def mono(loader, go_reader, script):
    for ptr in u.components(go_reader.read()):
        try:
            r = ptr.deref()
            if r.type.name == "MonoBehaviour" and u.script_name(r.read()) == script:
                return r, r.read_typetree()
        except Exception:
            continue
    return None, None


def extract(key):
    src = OUT / key
    gameplay = json.loads((src / "gameplay.json").read_text())
    out_dir = src / "vfx"
    if out_dir.exists():
        import shutil
        shutil.rmtree(out_dir)
    out_dir.mkdir(parents=True)
    loader = Loader()
    baked, effects, projectiles, sounds = {}, {}, {}, {}
    ir_reader = unity_fx.EffectReader(loader.deref, out_dir / "fxtex", loader.material)
    ir = {}

    def read_ir(name, go, material=None):
        if name in ir:
            return
        try:
            ir[name] = ir_reader.read(go, material)
        except Exception as e:  # one broken prefab never loses the character's other effects
            print(f"  effect IR {name}: {e}")
    wanted = {}
    import ror2_states
    cfg = json.loads((ROOT / "data/ror2_roster.json").read_text())["models"][key]
    roots = [d["state"] for sk in gameplay["skills"] for d in sk.get("defs", [])[:1] if d.get("state")]
    roots += [e["state"] for e in cfg.get("extra_attacks", [])]
    if gameplay["stats"].get("death_state"):  # CharacterDeathBehavior.deathState: death explosions / bursts
        roots.append(gameplay["stats"]["death_state"])
    state_fields = {}
    for r in roots:  # only the character's own skill chains (configs hold every state of the loaded bundles)
        for st in ror2_states.analyze(r, gameplay["configs"], depth=10)["steps"]:
            state_fields[st["state"]] = st["fields"]
    for state, fields in state_fields.items():
        for field, value in fields.items():
            if isinstance(value, dict) and value.get("object") and value.get("type") in ("GameObject", None):
                if "projectile" in field.lower():
                    projectiles.setdefault(value["object"], None)
                elif any(w in field.lower() for w in EFFECT_FIELDS):
                    wanted[value["object"]] = field
    wanted.update({n: "extra" for n in cfg.get("extra_vfx", [])})
    hit_sounds = {}  # NetworkSoundEventDef name -> Wwise event (played where the attack lands)
    for state, fields in state_fields.items():
        for field, value in fields.items():
            if isinstance(value, dict) and value.get("type") == "MonoBehaviour" and "sound" in field.lower() and value.get("object"):
                hit_sounds.setdefault(value["object"], None)
    for n in cfg.get("extra_projectiles", []):  # body-driven projectiles (Magma Worm meatballs)
        projectiles.setdefault(n, None)

    def named_projectiles(node):  # reviewed overrides naming a projectile ("projectile": "BeetleQueenAcid")
        if isinstance(node, dict):
            for k_, v_ in node.items():
                if k_ == "projectile" and isinstance(v_, str) and v_:
                    yield v_
                else:
                    yield from named_projectiles(v_)
        elif isinstance(node, list):
            for v_ in node:
                yield from named_projectiles(v_)
    for n in named_projectiles(cfg.get("attack_overrides", {})):
        projectiles.setdefault(n, None)
    ref = ROOT / "data" / "reference" / "ror2" / f"{key}.json"
    if ref.exists():  # projectiles the original fired in the reference lab
        for n in json.loads(ref.read_text(encoding="utf-8")).get("projectiles", {}):
            projectiles.setdefault(n, None)

    def load_effect(name):
        if not name or name in effects:
            return name if name in effects else None
        go = loader.prefab(name)
        if go is None:
            print(f"  effect {name}: prefab not found")
            return None
        effects[name] = effect(loader, go, out_dir, baked)
        sounds[name] = effect_sounds(go, loader)
        read_ir(name, go)
        print(f"  effect {name}: {len(effects[name]['layers'])} layers")
        return name

    for name in sorted(wanted):
        load_effect(name)
    for name in sorted(projectiles):
        go = loader.prefab(name)
        if go is None:
            print(f"  projectile {name}: prefab not found")
            continue
        info = {}
        r, pc = mono(loader, go, "ProjectileController")
        if pc:
            ghost = prefab_field(loader, r, pc, "ghostPrefab")
            if ghost is not None:
                gname = ghost.read().m_Name
                effects.setdefault(gname, effect(loader, ghost, out_dir, baked))
                read_ir(gname, ghost)
                info["ghost"] = gname
        for script, field in (("ProjectileImpactExplosion", "impactEffect"), ("ProjectileSingleTargetImpact", "impactEffect"),
                              ("ProjectileExplosion", "explosionEffect"), ("ProjectileImpactExplosion", "explosionEffect")):
            r2, t = mono(loader, go, script)
            if t and "impact" not in info:
                eff = prefab_field(loader, r2, t, field)
                if eff is not None:
                    ename = eff.read().m_Name
                    effects.setdefault(ename, effect(loader, eff, out_dir, baked))
                    sounds.setdefault(ename, effect_sounds(eff, loader))
                    read_ir(ename, eff)
                    info["impact"] = ename
        _, simple = mono(loader, go, "ProjectileSimple")
        if simple:
            info["speed"] = float(simple.get("desiredForwardSpeed") or simple.get("velocity") or 0)
            info["lifetime"] = float(simple.get("lifetime") or 0)
        projectiles[name] = info
        print(f"  projectile {name}: {info}")
    # body particle systems (wisp flames, worm glow, void mist): persistent effects on their model dummies (700+)
    model = json.loads((src / "model.json").read_text())
    persistent = []
    if model.get("body_fx"):
        body = loader.prefab(cfg["body"])
        mdl = next((go for go, _ in u.walk(body.read()) if go.m_Name == cfg["mdl"]), None) if body is not None else None
        if mdl is not None:
            root = mdl
            by_path = {u.path_of(go, root): go for go, _ in u.walk(root)}
            for b in model["body_fx"]:
                go = by_path.get(b["path"]) or next((g for g, _ in u.walk(root) if g.m_Name == b["name"]), None)
                if go is None:
                    continue
                name = "body:" + b["name"]
                fx = effect(loader, go, out_dir, baked, b.get("material"))
                read_ir(name, go, b.get("material"))
                # persistent body effects keep continuous emitters only (footstep / impact bursts are event-driven in RoR2)
                fx["layers"] = [l for l in fx["layers"] if l["kind"] != "sprite" or l.get("continuous") or l.get("life", 0) <= 0]
                for layer in fx["layers"]:  # the effect sits at its own dummy: drop the subtree root offset
                    layer["offset"] = [0.0, 0.0, 0.0] if layer.get("name") == b["name"] else layer.get("offset", [0, 0, 0])
                if fx["layers"]:
                    effects[name] = fx
                    if b.get("kind") == "leg":
                        width = next((l["width"] for l in fx["layers"] if l["kind"] == "line"), 0.3)
                        persistent.append({"t": 0.0, "type": "leg", "fx": name, "dummy": b["dummy"], "width": width})
                    else:
                        persistent.append({"t": 0.0, "type": "attach", "fx": name, "dummy": b["dummy"], "duration": 1e9})
            print(f"  body effects: {len(persistent)}")
    for n in list(hit_sounds):
        hit_sounds[n] = network_sound(loader, n)
        print(f"  hit sound {n}: {hit_sounds[n]}")
    (out_dir / "effects.json").write_text(json.dumps({"persistent": persistent, "effects": effects, "projectiles": {k: v for k, v in projectiles.items() if v is not None},
                                                      "wanted_fields": wanted, "sounds": {k: v for k, v in sounds.items() if v},
                                                      "hit_sounds": {k: v for k, v in hit_sounds.items() if v}}, indent=1))
    (out_dir / "fx_ir.json").write_text(json.dumps({"effects": ir}, indent=1))
    print(f"{key}: {len(effects)} effects, {len(projectiles)} projectiles, {len(baked)} sprites")


if __name__ == "__main__":
    for k in sys.argv[1:]:
        extract(k)
