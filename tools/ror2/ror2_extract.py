"""Extract one Risk of Rain 2 character into the intermediate files the Nightreign builders consume.

    tools/.venv/Scripts/python.exe tools/ror2/ror2_extract.py <roster key>      (data/ror2_roster.json)

Writes extracted/ror2/<key>/ (never committed):
  skeleton.json       bones in Nightreign model space: synthetic 'Master' root at the body's feet (ModelBase), the
                      Unity hierarchy turned 180 deg about Y (FromSoftware characters face -Z) and the model scale
                      baked into translations; reference pose = Unity rest pose.  (format of nr-skeleton)
  model.json          skinned meshes (bind pose, model space), materials -> texture names, FLVER dummies
                      (ChildLocator transforms 100+, HitBox capsule end points 300+) for NrTool unity-model
  textures/*.dds      BC7 albedo/emissive, BC5 normal maps (DXT5nm swizzle resolved), full mip chains
  clips/<id>.json     Havok spline clips (hk_spline_encode) + manifest.json; clips.json = per-clip float curves
                      (e.g. Bite.hitBoxActive windows), animation events, root motion summary
  controller.json     animator layers/states -> clip ids, speeds, speed parameters
  gameplay.json       CharacterBody stats, skills (SkillDef -> entity state), AISkillDrivers, entity-state configs,
                      hitbox groups, projectiles, sounds (from bundles + extracted/ror2/il_entitystates.json)
"""
import argparse
import json
import math
import zlib
import re
from pathlib import Path
import struct
import sys

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import ror2_unity as u  # noqa: E402
from unity_anim import UnityClip  # noqa: E402
from hk_spline_encode import encode_clip  # noqa: E402
import ror2_catalog  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "extracted/ror2"
R180 = np.diag([-1.0, 1.0, -1.0, 1.0])
FPS = 30


def roster():
    return json.loads((ROOT / "data/ror2_roster.json").read_text())["models"]


def world_scale():
    """Global RoR2 -> Nightreign size factor (roster world_scale; the builder scales gameplay distances by the same)."""
    return float(json.loads((ROOT / "data/ror2_roster.json").read_text()).get("world_scale", 1.0))


def _f(v):
    return float(v) if v is not None else None


# --------------------------------------------------------------------------------------------------- skeleton

def unit_columns(a):
    """Rotation part of a (possibly scaled) 3x3 basis: every axis normalized to length 1."""
    n = np.linalg.norm(a, axis=0)
    n[n < 1e-9] = 1.0
    return a / n[None, :]


class Rig:
    """Bone set and the Unity <-> Nightreign space conversion of one model (mdl GameObject under ModelBase)."""

    def __init__(self, env, body, mdl, model_base, renderers, clip_paths, extra_bones=(), model_root=None, hover=0.0, scale=1.0):
        self.env, self.mdl, self.base = env, mdl, model_base
        self.model_root = model_root or mdl
        lift = np.eye(4)
        lift[1, 3] = hover  # flyers: Nightreign NPCs stand on the ground, RoR2 flyers float above it
        base = u.local_matrix(u.transform(model_base))
        base[:3, 3] = 0.0  # the origin's rotation/scale belong to the model (Vagrant "Model Base" x4), its position does not
        resize = np.diag([scale, scale, scale, 1.0])  # reviewed size change for Nightreign arenas (roster model_scale)
        self.mdl_matrix = lift @ R180 @ resize @ base @ u.world_matrix(mdl, stop=model_base)  # mdl relative to the feet origin
        self.scale = float(np.cbrt(abs(np.linalg.det(self.mdl_matrix[:3, :3]))))
        # transforms by path relative to mdl
        self.by_path, self.parent_path, self.tr = {}, {}, {}
        # the standalone model prefab holds the complete hierarchy (the body prefab's copy is a stripped stub)
        for go, _ in u.walk(self.model_root):
            if go.object_reader.path_id == self.model_root.object_reader.path_id:
                continue
            path = u.path_of(go, self.model_root)
            self.by_path[path] = go
            self.tr[path] = u.transform(go)
            self.parent_path[path] = path.rsplit("/", 1)[0] if "/" in path else ""
        skinned = set()
        self.renderers = renderers
        for r in renderers:
            for b in r.m_Bones:
                go = b.read().m_GameObject.read()
                skinned.add(u.path_of(go, self.model_root))
        wanted = set(skinned) | {p for p in clip_paths if p in self.by_path} | set(extra_bones)
        closure = set()
        for p in wanted:
            while p:
                closure.add(p)
                p = self.parent_path[p]
        # depth-first order from the mdl root
        self.bones = ["Master"]
        for go, _ in u.walk(self.model_root):
            if go.object_reader.path_id == self.model_root.object_reader.path_id:
                continue
            p = u.path_of(go, self.model_root)
            if p in closure:
                self.bones.append(p)
        self.index = {p: i for i, p in enumerate(self.bones)}
        names = [p.rsplit("/", 1)[-1] for p in self.bones]
        seen = {}
        self.names = []
        for n in names:  # unique, ASCII bone names
            k = seen.get(n, 0)
            seen[n] = k + 1
            self.names.append(n if k == 0 else f"{n}_{k}")
        self.rest_local = {p: u.local_matrix(self.tr[p]) for p in self.bones[1:]}

    def bone_parent(self, path):
        p = self.parent_path[path]
        return self.index[p] if p else 0

    def world(self, locals_):
        """Model-space matrices (unscaled) of every bone from Unity local matrices {path: 4x4}."""
        out = [np.eye(4)]
        for path in self.bones[1:]:
            parent = self.parent_path[path]
            m = (out[self.index[parent]] if parent else self.mdl_matrix_unscaled_root()) @ locals_[path]
            out.append(m)
        return out

    def mdl_matrix_unscaled_root(self):
        return self.mdl_matrix

    def nr_locals(self, worlds):
        """Nightreign local (t, q, s) per bone from model-space worlds: the global model scale is divided out of the
        rotation/scale part (positions keep metres), parent-relative afterwards."""
        normalized = []
        for m in worlds:
            n = m.copy()
            n[:3, :3] = unit_columns(m[:3, :3])  # per-bone scale removed (armature x100, model x0.15): unit-scale bones
            normalized.append(n)
        normalized[0] = np.eye(4)
        out = []
        for i, path in enumerate(self.bones):
            if i == 0:
                out.append(((0.0, 0.0, 0.0), (0.0, 0.0, 0.0, 1.0), (1.0, 1.0, 1.0)))
                continue
            parent = self.bone_parent(path)
            local = np.linalg.inv(normalized[parent]) @ normalized[i]
            t, q, s = u.decompose(local)
            out.append((tuple(map(float, t)), tuple(map(float, q)), tuple(map(float, s))))
        return out, normalized

    def skeleton_json(self):
        worlds = self.world(self.rest_local)
        locals_, _ = self.nr_locals(worlds)
        bones = []
        for i, (path, (t, q, s)) in enumerate(zip(self.bones, locals_)):
            bones.append({"name": self.names[i], "path": path, "lock_translation": False,
                          "parent": -1 if i == 0 else self.bone_parent(path),
                          "t": [*t, 0.0], "r": list(q), "s": [*s, 0.0]})
        return {"bones": bones, "model_scale": self.scale, "source": "Risk of Rain 2 (Unity)"}


def _qmul(a, b):
    x1, y1, z1, w1 = a
    x2, y2, z2, w2 = b
    return np.array([w1 * x2 + x1 * w2 + y1 * z2 - z1 * y2, w1 * y2 - x1 * z2 + y1 * w2 + z1 * x2,
                     w1 * z2 + x1 * y2 - y1 * x2 + z1 * w2, w1 * w2 - x1 * x2 - y1 * y2 - z1 * z2])


def _qinv(q):
    return np.array([-q[0], -q[1], -q[2], q[3]]) / max(1e-12, float(np.dot(q, q)))


def shader_name(mat_reader):
    try:
        sh = resolve(mat_reader, mat_reader.read_typetree()["m_Shader"])
        return sh.read().m_ParsedForm.m_Name if sh is not None else ""
    except Exception:
        return ""


def active_in_hierarchy(go):
    """Unity activeInHierarchy: the GameObject and every ancestor are active (death-effect children stay hidden)."""
    t = u.transform(go)
    while True:
        if not t.m_GameObject.read().m_IsActive:
            return False
        if t.m_Father.m_PathID == 0:
            return True
        t = t.m_Father.read()


class _Ptr:
    def __init__(self, obj):
        self.obj = obj

    def read(self):
        return self.obj


class RigidPart:
    """A MeshRenderer + mesh rigidly attached to its nearest skeleton ancestor (single-bone skinning)."""

    def __init__(self, go, renderer, mesh_reader, root):
        self.go, self._nbl_root = go, root
        self.m_GameObject = _Ptr(go)
        self.m_Mesh = _Ptr(mesh_reader.read())
        self.m_Materials = renderer.m_Materials
        self.m_Bones = []

    def attach(self, rig):
        p = u.path_of(self.go, self._nbl_root)
        while p and p not in rig.index:
            p = p.rsplit("/", 1)[0] if "/" in p else ""
        return rig.index[p] if p else 0


def strider_legs(mdl, mdl_scripts, posed, rig, unit, skin, dummies):
    """Clay Dunestrider: RoR2's legs are procedural, not animated. StriderLegController (RoR2/StriderLegController.cs)
    keeps eight feet planted in WORLD space; a foot replants (replantDuration, lerpCurve, sin arc replantHeight, overstep
    past its reference) when its reference transform (the bone Foot.00N, carried by the body) drifts stabilityRadius
    from the plant, and each foot snaps to the ground by a raycast. Every foot draws a MultiPointBezierCurveLine
    LineRenderer (matGooTrailLegs, Opaque Cloud Remap) from the pot's TentacleCenter through a Midpoint child of the
    foot to the FootEnd child. The walk clips are single poses: all leg motion is this controller. Until 2026-11-19 the
    legs were skinned tubes glued to the reference bones, sliding along with the body (owner: "legs are not at all the
    legs from the game").

    Returns the controller's settings in Nightreign model space (meters, forward -Z), plus dummies for the socket (740)
    and each reference foot (741 + i) so their clip tracks are baked; the DLL (lab::Ror2Controller legs) runs the
    controller and draws the lines through the effect world ("StriderLeg", export_effects.py). None if not a strider."""
    from unity_fx import hermite
    legc = mdl_scripts.get("StriderLegController")
    anim = u.component(mdl, "Animator")
    if not legc or anim is None:
        return None
    feet, socket, socket_vel, line, material = [], None, None, None, None
    for n, foot in enumerate(legc.get("feet", [])):
        fake_r, ref_r = resolve(anim, foot.get("transform")), resolve(anim, foot.get("referenceTransform"))
        if fake_r is None or ref_r is None:
            continue
        fake = fake_r.read().m_GameObject.read()
        bez = u.scripts(fake).get("MultiPointBezierCurveLine")
        lr = u.component(fake, "LineRenderer")
        verts = (bez or {}).get("vertexList", [])
        if lr is None or len(verts) != 3:
            print(f"strider legs: {fake.m_Name} has no 3-point bezier line", flush=True)
            continue
        vr = [resolve(anim, v.get("vertexTransform")) for v in verts]
        if any(r is None for r in vr):
            continue
        vgo = [r.read().m_GameObject.read() for r in vr]
        _, m_fake = posed(fake)
        _, m_mid = posed(vgo[1])
        _, m_end = posed(vgo[2])
        vel = lambda m, v: (m[:3, :3] @ np.array([v["x"], v["y"], v["z"]], dtype=float)).round(4).tolist()
        if socket is None:
            sb, m_sock = posed(vgo[0])
            socket = 740
            dummies.append({"id": socket, "name": f"strider:{vgo[0].m_Name}", "bone": sb, "position": m_sock[:3, 3].tolist(),
                            "forward": [0, 0, 1], "up": [0, 1, 0]})
            socket_vel = vel(m_sock, verts[0]["localVelocity"])
        rb, m_ref = posed(ref_r.read().m_GameObject.read())
        did = 741 + len(feet)
        dummies.append({"id": did, "name": f"strider:{ref_r.read().m_GameObject.read().m_Name}", "bone": rb,
                        "position": m_ref[:3, 3].tolist(), "forward": [0, 0, 1], "up": [0, 1, 0]})
        feet.append({"reference": did, "line": fake.m_Name,
                     "mid": (m_mid[:3, 3] - m_fake[:3, 3]).round(4).tolist(), "mid_vel": vel(m_mid, verts[1]["localVelocity"]),
                     "end": (m_end[:3, 3] - m_fake[:3, 3]).round(4).tolist(), "end_vel": vel(m_end, verts[2]["localVelocity"])})
        if line is None:
            line = {"object": fake.m_Name, "positions": len(bez.get("linePositionList", [])) or 16,
                    "width": round(float(lr.read_typetree().get("m_Parameters", {}).get("widthMultiplier", 1.0) or 1.0) * unit, 4)}
            material = skin.get(fake.m_Name, {}).get("material")
    if not feet:
        return None
    keys = (legc.get("lerpCurve") or {}).get("m_Curve") or [{"time": 0, "value": 0}, {"time": 1, "value": 1}]
    out = {"socket": socket, "socket_vel": socket_vel, "feet": feet, "line": {**line, "material": material},
           "stability_radius": round(float(legc["stabilityRadius"]) * unit, 4),
           "replant_duration": float(legc["replantDuration"]),
           "replant_height": round(float(legc["replantHeight"]) * unit, 4),
           "overstep": round(float(legc["overstepDistance"]) * unit, 4),
           "foot_damp": float(legc["footDampTime"]),
           "raycast_frequency": float(legc.get("footRaycastFrequency", 0.2)),
           "max_replanting": int(legc.get("maxFeetReplantingAtOnce", 9999)),
           "lerp": [round(hermite(keys, i / 32), 4) for i in range(33)],
           "plant_sound": legc.get("footPlantString") or "", "move_sound": legc.get("footMoveString") or ""}
    print(f"strider legs: {len(feet)} procedural feet (stability {out['stability_radius']} m, replant "
          f"{out['replant_duration']} s, line {line['object']} / {material})", flush=True)
    return out


def rest_height(rig, renderers, model_root, bounds=False):
    """Vertical extent (m) of the meshes posed on the rest skeleton (Unity skinning), at the rig's own scale."""
    from UnityPy.helpers.MeshHelper import MeshHandler
    rest = rig.world(rig.rest_local)
    lo, hi = 1e9, -1e9
    for smr in renderers:
        mesh = smr.m_Mesh.read()
        h = MeshHandler(mesh)
        h.process()
        verts = np.c_[np.array(h.m_Vertices), np.ones(len(h.m_Vertices))]
        bindposes = [u.unity_matrix(b) for b in mesh.m_BindPose]
        if isinstance(smr, RigidPart):
            bindposes = []
        if bindposes and h.m_BoneIndices:
            bone_index = [rig.index[u.path_of(b.read().m_GameObject.read(), getattr(smr, "_nbl_root", model_root))] for b in smr.m_Bones]
            weights = h.m_BoneWeights or [(1.0, 0.0, 0.0, 0.0)] * len(verts)
            skin_m = np.array([rest[bone_index[k]] @ bp for k, bp in enumerate(bindposes)])
            idx = np.array([(list(ix) + [0, 0, 0, 0])[:4] for ix in h.m_BoneIndices])
            wts = np.array([(list(ws) + [0, 0, 0, 0])[:4] for ws in weights], dtype=float)
            wts /= np.maximum(wts.sum(1, keepdims=True), 1e-9)
            pos = np.einsum("nab,nb->na", np.einsum("nj,njab->nab", wts, skin_m[idx]), verts)
        else:
            pos = verts @ (rig.mdl_matrix @ u.world_matrix(smr.m_GameObject.read(), stop=getattr(smr, "_nbl_root", model_root))).T
        lo, hi = min(lo, float(pos[:, 1].min())), max(hi, float(pos[:, 1].max()))
    return (lo, hi) if bounds else max(1e-3, hi - lo)


# --------------------------------------------------------------------------------------------------- textures

DXGI = {"a": (72, 8, "BC1_UNORM_SRGB", 0), "n": (98, 16, "BC7_UNORM", 106),  # matches native Nightreign character textures
        "m": (80, 8, "BC4_UNORM", 103)}  # metallic: single channel, as native _m (ATI1 / BC4)


def _dds(width, height, levels, dxgi, block_bytes):
    flags = 0x1 | 0x2 | 0x4 | 0x1000 | 0x20000 | 0x80000
    pitch = max(1, (width + 3) // 4) * max(1, (height + 3) // 4) * block_bytes
    header = struct.pack("<4sIIIIIII44x", b"DDS ", 124, flags, height, width, pitch, 0, levels)
    pf = struct.pack("<II4s20x", 32, 0x4, b"DX10")
    caps = struct.pack("<IIII4x", 0x1000 | 0x400000 | 0x8, 0, 0, 0)
    dx10 = struct.pack("<IIIII", dxgi, 3, 0, 1, 0)
    return header + pf + caps + dx10


def write_dds(image, path, kind):
    """kind 'a': BC1 sRGB (albedo/emissive, as native c4350 _a); 'n': BC7 UNORM with normal XY in RG and a neutral
    128 blue (native _n keep XY in RG and a mask in B)."""
    import etcpak
    from PIL import Image
    img = image.convert("RGBA")
    if kind == "n":
        r, g, _, _ = img.split()
        img = Image.merge("RGBA", (r, g, Image.new("L", img.size, 128), Image.new("L", img.size, 255)))
    w, h = img.size
    w4, h4 = max(4, (w + 3) // 4 * 4), max(4, (h + 3) // 4 * 4)
    if (w4, h4) != (w, h):
        img = img.resize((w4, h4), Image.LANCZOS)
    dxgi, block, label, tpf_format = DXGI[kind]
    levels, data, cur = 0, b"", img
    while True:
        cw, ch = cur.size
        raw = cur.tobytes("raw", "RGBA")  # etcpak reads RGBA (verified by decode round trip)
        data += (etcpak.compress_bc1(raw, cw, ch) if kind == "a" else etcpak.compress_bc4(raw, cw, ch) if kind == "m"
                 else etcpak.compress_bc7(raw, cw, ch, None))
        levels += 1
        if cw <= 4 or ch <= 4:
            break
        cur = cur.resize((max(4, cw // 2), max(4, ch // 2)), Image.LANCZOS)
    Path(path).write_bytes(_dds(w4, h4, levels, dxgi, block) + data)
    return {"width": w4, "height": h4, "mips": levels, "format": label, "tpf_format": tpf_format}


def bake_emission(image, color, power):
    """Emission map x _EmColor x _EmPower in linear light, back to sRGB (None when it emits nothing)."""
    from PIL import Image
    a = np.asarray(image.convert("RGB"), dtype=np.float64) / 255.0
    lin = a ** 2.2 * np.clip(color, 0, None)[None, None, :] ** 2.2 * max(0.0, power)
    if lin.max() < 1e-3:
        return None
    out = np.clip(lin, 0, 1) ** (1 / 2.2)
    return Image.fromarray((out * 255).astype(np.uint8), "RGB").convert("RGBA")


def bake_fresnel_average(image, ramp, power, boost):
    """Static fallback for Hopoo Standard's albedo * (1 + boost * ramp(N.V ** power)).

    Average over visible surface angles, in linear light. This retains the source
    ramp's colour/brightness without baking a camera direction onto the body.
    View-dependent Fresnel still needs a native shader adaptation.
    """
    from PIL import Image
    rgba = np.asarray(image.convert("RGBA"), dtype=np.float64) / 255.0
    ramp_rgb = np.asarray(ramp.convert("RGB"), dtype=np.float64) / 255.0
    linear = lambda a: np.where(a <= 0.04045, a / 12.92, ((a + 0.055) / 1.055) ** 2.4)
    # Texel centres and clamped bilinear sampling, like the source shader.
    x = ((np.arange(1024) + 0.5) / 1024) ** max(0.001, power)
    col = np.clip(x * ramp.width - 0.5, 0, ramp.width - 1)
    left = col.astype(int)
    right = np.minimum(left + 1, ramp.width - 1)
    row = linear(ramp_rgb).mean(axis=0)
    samples = row[left] * (1 - (col - left)[:, None]) + row[right] * (col - left)[:, None]
    gain = 1 + max(0, boost) * samples.mean(axis=0)
    rgb = np.clip(linear(rgba[..., :3]) * gain, 0, 1)
    rgba[..., :3] = np.where(rgb <= 0.0031308, rgb * 12.92, 1.055 * rgb ** (1 / 2.4) - 0.055)
    return Image.fromarray(np.uint8(np.round(rgba * 255)), "RGBA"), gain.tolist()


def add_fresnel_fill(image, material, textures, out):
    """Keep a small share of the source Fresnel term visible on the unlit side of the bell."""
    from PIL import Image
    gain = np.array(material["fresnel_average"]["gain_linear"])
    # Native character shading suppresses the entire ramp in shadow. Approximate ambient
    # reflection through the additive slot, leaving the disabled source emission map off.
    factor = np.maximum(0, 1 - 1 / gain) * 0.04
    rgb = np.asarray(image.convert("RGB"), dtype=float) / 255
    fill = Image.fromarray(np.rint(255 * rgb * factor ** (1 / 2.2)).astype(np.uint8))
    name = tex_name(material["albedo"] + "_ambient")
    textures[name] = write_dds(fill, out / "textures" / f"{name}.dds", "a")
    material["emissive"] = name


def bake_flowmap(main_img, height_img, flow_img, flow_scale):
    """RoR2 Hopoo FLOWMAP (matMagmaWorm): _MainTex is a near-white detail map; the dark rock and the glowing lava in the
    plate seams come from the shader (_FlowHeightmap through _FlowHeightRamp x the scrolling _FlowTex lava). Baked here:
    seams = low heightmap (texMagmaWormHeight2: plates ~0.85-0.95, seams < 0.7) -> lava albedo + emission, plates ->
    charred rock. The lava texture (tiled _FlowTextureScaleFactor) modulates both. Returns (albedo, emissive) RGBA."""
    from PIL import Image
    w, h = main_img.size
    main = np.asarray(main_img.convert("RGB"), dtype=np.float32) / 255.0
    ht = np.asarray(height_img.convert("L").resize((w, h), Image.BILINEAR), dtype=np.float32) / 255.0
    if flow_img is not None:
        reps = max(1, int(round(flow_scale)))
        tile = flow_img.convert("L").resize((max(4, w // reps), max(4, h // reps)), Image.BILINEAR)
        fl = np.tile(np.asarray(tile, dtype=np.float32) / 255.0, (reps + 1, reps + 1))[:h, :w]
    else:
        fl = np.full((h, w), 0.8, np.float32)
    x = np.clip((0.80 - ht) / 0.20, 0, 1)
    lava = x * x * (3 - 2 * x) * (ht > 0.05)  # smoothstep: seams glow, plates do not (0 = no texel data)
    heat = 0.55 + 0.45 * fl
    rock = main * np.array([0.24, 0.2, 0.18], np.float32) * (0.75 + 0.25 * fl[..., None])
    hot = np.array([1.0, 0.42, 0.06], np.float32) * heat[..., None]
    alb = rock * (1 - lava[..., None]) + hot * lava[..., None]
    emi = np.array([1.0, 0.38, 0.04], np.float32) * (lava * heat)[..., None]
    to8 = lambda a: Image.fromarray((np.clip(a, 0, 1) * 255 + 0.5).astype(np.uint8), "RGB").convert("RGBA")
    return to8(alb), to8(emi)


def bake_hgstandard(main_img, mat, floats, uv, pos, nrm, cols, faces, unit):
    """RoR2 'Hopoo Games/Deferred/Standard' looks that a plain albedo cannot carry, baked into the albedo in UV space:
    _SplatmapOn blends the triplanar-projected _GreenChannelTex / _BlueChannelTex over the main texture by the splat
    weights (_SplatmapTex in UV space, else the vertex colours) plus the channel biases; _ColorsOn tints by the vertex
    colours. Every triangle is rasterised in UV space to get its object-space position / normal / colour per texel."""
    from PIL import Image
    size = min(1024, max(256, main_img.width))
    main = np.asarray(main_img.convert("RGBA").resize((size, size)), dtype=np.float32) / 255.0

    def tex(slot):
        ptr = None
        sp = mat.read_typetree()["m_SavedProperties"]
        for k, v in sp["m_TexEnvs"]:
            if k == slot:
                ptr = v["m_Texture"]
        r = resolve(mat, ptr) if ptr and ptr.get("m_PathID") else None
        if r is None:
            return None
        try:
            return np.asarray(r.read().image.convert("RGBA"), dtype=np.float32) / 255.0
        except Exception:
            return None
    splat_on, colors_on = floats.get("_SplatmapOn", 0) >= 0.5, floats.get("_ColorsOn", 0) >= 0.5
    green, blue = (tex("_GreenChannelTex"), tex("_BlueChannelTex")) if splat_on else (None, None)
    splat_tex = tex("_SplatmapTex") if splat_on else None
    if splat_tex is not None:
        splat_tex = np.asarray(Image.fromarray((splat_tex * 255).astype(np.uint8)).resize((size, size)), dtype=np.float32) / 255.0
    if not (splat_on and (green is not None or blue is not None)):
        return main_img
    P = np.zeros((size, size, 3), np.float32)
    N = np.zeros((size, size, 3), np.float32)
    C = np.ones((size, size, 4), np.float32)
    covered = np.zeros((size, size), bool)
    uvp = np.array(uv, np.float32) * (size - 1)
    for a, b, c in faces:
        t = uvp[[a, b, c]]
        x0, y0 = np.floor(t.min(0)).astype(int)
        x1, y1 = np.ceil(t.max(0)).astype(int)
        if x1 < 0 or y1 < 0 or x0 >= size or y0 >= size or (x1 - x0) * (y1 - y0) > size * size // 4:
            continue
        xs, ys = np.meshgrid(np.arange(max(0, x0), min(size, x1 + 1)), np.arange(max(0, y0), min(size, y1 + 1)))
        d = (t[1, 1] - t[2, 1]) * (t[0, 0] - t[2, 0]) + (t[2, 0] - t[1, 0]) * (t[0, 1] - t[2, 1])
        if abs(d) < 1e-9:
            continue
        l0 = ((t[1, 1] - t[2, 1]) * (xs - t[2, 0]) + (t[2, 0] - t[1, 0]) * (ys - t[2, 1])) / d
        l1 = ((t[2, 1] - t[0, 1]) * (xs - t[2, 0]) + (t[0, 0] - t[2, 0]) * (ys - t[2, 1])) / d
        l2 = 1 - l0 - l1
        inside = (l0 >= -0.02) & (l1 >= -0.02) & (l2 >= -0.02)
        if not inside.any():
            continue
        ys_, xs_ = ys[inside], xs[inside]
        w = np.stack([l0[inside], l1[inside], l2[inside]], 1)
        P[ys_, xs_] = w @ pos[[a, b, c]]
        N[ys_, xs_] = w @ nrm[[a, b, c]]
        if cols is not None:
            C[ys_, xs_] = w @ cols[[a, b, c]]
        covered[ys_, xs_] = True
    out = main.copy()

    def triplanar(img, k):
        if img is None:
            return None
        h, wd = img.shape[:2]
        p = P / max(unit, 1e-6) * k  # RoR2 object-space metres x tile scale
        n = np.abs(N) + 1e-6
        n /= n.sum(-1, keepdims=True)
        def at(u, v):
            return img[(np.floor(v * h).astype(int)) % h, (np.floor(u * wd).astype(int)) % wd]
        return at(p[..., 1], p[..., 2]) * n[..., 0:1] + at(p[..., 0], p[..., 2]) * n[..., 1:2] + at(p[..., 0], p[..., 1]) * n[..., 2:3]
    if splat_on:
        src = splat_tex if splat_tex is not None else C
        tile = float(floats.get("_SplatmapTileScale", 1.0) or 1.0)
        for img, ch, bias in ((green, 1, "_GreenChannelBias"), (blue, 2, "_BlueChannelBias")):
            layer = triplanar(img, tile)
            if layer is None:
                continue
            wgt = np.clip(src[..., ch:ch + 1] + float(floats.get(bias, 0.0)), 0, 1)
            out[..., :3] = np.where(covered[..., None], out[..., :3] * (1 - wgt) + layer[..., :3] * wgt, out[..., :3])
    # USE_VERTEX_COLORS: the vertex colours are splat / effect masks in RoR2's shader, never an albedo tint
    # (multiplying by them turned the Void Jailer and Voidling red / green).
    return Image.fromarray((np.clip(out, 0, 1) * 255).astype(np.uint8), "RGBA")


def tex_name(s):
    """FLVER texture names: letters, digits and '_' only. 'c8270_matTitan_TitanMesh.001' read as a file extension in
    game and the Stone Titan drew untextured white (2026-10-12)."""
    return re.sub(r"[^A-Za-z0-9_]", "_", s)[:60]


def lift_albedo(img, target=0.16, cap=4.0):
    """RoR2's Hopoo shaders light characters with wrap diffuse, rim light and a bright ambient; under Nightreign's PBR
    lighting the same dark hand-painted albedos (Stone Golem: mean sRGB 41) read as black. Raise the linear mean
    toward `target` (at most x`cap`), leaving bright textures (Mithrix) unchanged."""
    from PIL import Image
    a = np.asarray(img.convert("RGBA"), dtype=np.float32) / 255.0
    lin = np.where(a[..., :3] <= 0.04045, a[..., :3] / 12.92, ((a[..., :3] + 0.055) / 1.055) ** 2.4)
    mean = float(lin.mean())
    k = min(cap, max(1.0, target / max(mean, 1e-4)))
    if k <= 1.01:
        return img
    lin = np.clip(lin * k, 0, 1)
    srgb = np.where(lin <= 0.0031308, lin * 12.92, 1.055 * lin ** (1 / 2.4) - 0.055)
    out = np.dstack([srgb, a[..., 3:]])
    return Image.fromarray((out * 255 + 0.5).astype(np.uint8), "RGBA")


def texture_image(tex_reader, normal=False):
    from PIL import Image
    tex = tex_reader.read()
    img = tex.image.convert("RGBA")  # UnityPy returns top-down rows
    if normal:
        r, g, b, a = img.split()
        if min(r.getextrema()[0], 250) >= 250 or a.getextrema() != (255, 255):  # DXT5nm: X in alpha, Y in green
            img = Image.merge("RGBA", (a, g, Image.new("L", img.size, 255), Image.new("L", img.size, 255)))
    return img


# --------------------------------------------------------------------------------------------------- extraction

def material_info(mat_reader):
    t = mat_reader.read_typetree()
    tex = {k: v["m_Texture"] for k, v in t["m_SavedProperties"]["m_TexEnvs"]}
    floats = dict(t["m_SavedProperties"]["m_Floats"])
    colors = {k: (c["r"], c["g"], c["b"], c["a"]) for k, c in t["m_SavedProperties"]["m_Colors"]}
    return t["m_Name"], tex, floats, colors


def deref(env, ptr):
    try:
        return ptr.deref()
    except Exception:
        return None


def resolve(mono_reader, ptr_dict):
    """PPtr dict {'m_FileID','m_PathID'} from a typetree -> object reader (same file or loaded external)."""
    if not ptr_dict or not ptr_dict.get("m_PathID"):
        return None
    af = mono_reader.assets_file
    fid = ptr_dict["m_FileID"]
    try:
        if fid == 0:
            target = af
        else:
            ext = af.externals[fid - 1]
            target = None
            for f in af.environment.files.values():
                for sub in getattr(f, "files", {}).values():
                    if getattr(sub, "name", "").lower() == ext.path.split("/")[-1].lower():
                        target = sub
        return target.objects[ptr_dict["m_PathID"]] if target else None
    except Exception:
        return None


def load_dependencies(env, guid):
    """Load the Addressables bundles an asset depends on (catalog) into the environment (textures of shared materials)."""
    loaded = getattr(env, "ror2_loaded", None)
    if loaded is None:
        loaded = env.ror2_loaded = {Path(f).name for f in env.files}
    for path in ror2_catalog.lookup(guid)[:1]:
        for bundle in ror2_catalog.bundle_of(path):
            if bundle not in loaded and (u.AA / bundle).exists():
                env.load_file(str(u.AA / bundle))
                loaded.add(bundle)


def extract(key):
    cfg = roster()[key]
    out = OUT / key
    (out / "textures").mkdir(parents=True, exist_ok=True)
    (out / "clips").mkdir(parents=True, exist_ok=True)
    env = u.load(*cfg["bundles"], extra=[*u.AA.glob("static_monolith_skindefparams_*.bundle")])
    body = u.find_prefab(env, cfg["body"])
    body_scripts = u.scripts(body)
    mdl = next(go for go, _ in u.walk(body) if go.m_Name == cfg["mdl"])
    # feet origin: ModelBase when present (walkers), else the model parent (flyers keep their body centre)
    model_base = next((go for go, _ in u.walk(body) if go.m_Name in (cfg.get("model_base", "ModelBase"), "Model Base")), None)
    model_base = model_base or u.transform(mdl).m_Father.read().m_GameObject.read()
    mdl_scripts = u.scripts(mdl)

    # ---- tables (TOS) and clips used by the controller
    # Prefab Animators carry no controller: ModelSkinController holds Addressables references (catalog GUIDs).
    stem = cfg["mdl"][3:] if cfg["mdl"].startswith("mdl") else cfg["mdl"]
    msc = mdl_scripts.get("ModelSkinController", {})
    want_ctrl = cfg.get("controller") or ror2_catalog.asset_name(msc.get("_animatorControllerAddress", {}).get("m_AssetGUID", "")) or f"anim{stem}"
    want_avatar = cfg.get("avatar") or msc.get("_avatarAddress", {}).get("m_SubObjectName") or f"{cfg['mdl']}Avatar"
    controller_reader = next((o for o in u.objects(env, "AnimatorController") if o.peek_name() == want_ctrl), None)
    avatar_reader = next((o for o in u.objects(env, "Avatar") if o.peek_name() == want_avatar), None)
    if controller_reader is None or avatar_reader is None:
        raise KeyError(f"controller {want_ctrl} / avatar {want_avatar} not found: "
                       f"{[o.peek_name() for o in u.objects(env, 'AnimatorController')]} {[o.peek_name() for o in u.objects(env, 'Avatar')]}")
    ct = controller_reader.read_typetree()
    tos = {}
    avatar = avatar_reader.read_typetree()
    tos.update({h: p for h, p in avatar["m_TOS"]})
    tos.update({h: p for h, p in ct["m_TOS"]})
    clip_ptrs = ct["m_AnimationClips"]
    clips = []
    for ptr in clip_ptrs:
        reader = resolve(controller_reader, ptr)
        clips.append(reader)
    decoded = []
    for reader in clips:
        if reader is None:
            decoded.append(None)
            continue
        tt = reader.read_typetree()
        uc = UnityClip(tt, tos)
        # AnimationEvents.CreateEffect / CreatePrefab spawn the event's objectReferenceParameter (a prefab) at the
        # child named by the string (the Parent's slam impact): keep that prefab's name with the event
        for e, raw in zip(uc.events, tt.get("m_Events", [])):
            ptr = raw.get("objectReferenceParameter") or {}
            if ptr.get("m_PathID"):
                try:
                    obj = resolve(reader, ptr)
                    e["object"] = obj.peek_name() if obj is not None else None
                except Exception:
                    e["object"] = None
        decoded.append(uc)
    clip_paths = set()
    for c in decoded:
        if c:
            clip_paths |= set(c.transforms)

    # ---- renderers (CharacterModel base renderer infos = what the game draws)
    # The body prefab's model is a stub (meshes/materials are attached at runtime through skins); the standalone
    # model prefab of the same name holds the same hierarchy with the meshes and default materials.
    model_root = None
    for o in u.objects(env, "GameObject"):
        if o.peek_name() != cfg.get("model_prefab", cfg["mdl"]):
            continue
        go = o.read()
        if u.transform(go).m_Father.m_PathID != 0:
            continue
        if any((c := u.component(g, "SkinnedMeshRenderer")) is not None and c.read_typetree()["m_Mesh"]["m_PathID"] for g, _ in u.walk(go)):
            model_root = go
            break
    if model_root is None:
        raise KeyError(f"no standalone model prefab {cfg['mdl']} with meshes")
    renderers, mats_by_renderer = [], {}
    allow = cfg.get("renderers")
    for go, _ in u.walk(model_root):
        c = u.component(go, "SkinnedMeshRenderer")
        if c is None or not c.read_typetree()["m_Mesh"]["m_PathID"]:
            continue
        if allow is not None and go.m_Name not in allow:
            continue
        if allow is None and (not go.m_IsActive or not c.read_typetree().get("m_Enabled", 1)):
            continue
        renderers.append(c.read())
    # Default skin: renderer -> material (and mesh replacement) by Addressables GUID (SkinDefParams).
    skin = {}
    skin_name = cfg.get("skin")
    if not skin_name:  # ModelSkinController.skins[0] -> SkinDef -> params address (catalog)
        try:
            msc_reader = next(p.deref() for p in u.components(mdl) if _is_script(p, "ModelSkinController"))
            defs = [resolve(msc_reader, ptr) for ptr in msc_reader.read_typetree()["skins"]]
            defs = [d for d in defs if d is not None]
            sd = next((d for d in defs if d.read_typetree()["m_Name"].endswith("Default")), defs[0] if defs else None)
            skin_name = ror2_catalog.asset_name(sd.read_typetree()["skinDefParamsAddress"]["m_AssetGUID"]) if sd is not None else None
        except Exception:
            skin_name = None
    skin_name = skin_name or f"skin{cfg['body']}Default_params"
    skin_objects = []
    for o in u.objects(env, "MonoBehaviour"):
        try:
            if u.script_name(o.read()) == "SkinDefParams":
                skin_objects.append(o)
        except Exception:
            pass
    order = skin_name if isinstance(skin_name, list) else [skin_name]
    skin_objects.sort(key=lambda o: order.index(o.read_typetree()["m_Name"]) if o.read_typetree()["m_Name"] in order else 99)
    for o in skin_objects:
        try:
            if u.script_name(o.read()) != "SkinDefParams":
                continue
            t = o.read_typetree()
        except Exception:
            continue
        names = skin_name if isinstance(skin_name, list) else [skin_name]
        if t["m_Name"] not in names:
            continue
        for info in t["rendererInfos"]:
            load_dependencies(env, info["defaultMaterialAddress"]["m_AssetGUID"])
            r = resolve(o, info["renderer"])
            name = r.read().m_GameObject.read().m_Name if r is not None else None
            skin.setdefault(name, {})["material"] = ror2_catalog.asset_name(info["defaultMaterialAddress"]["m_AssetGUID"])
        for rep_ in t["meshReplacements"]:
            r = resolve(o, rep_["renderer"])
            name = r.read().m_GameObject.read().m_Name if r is not None else None
            skin.setdefault(name, {})["mesh"] = rep_["meshAddress"]["m_SubObjectName"] or ror2_catalog.asset_name(rep_["meshAddress"]["m_AssetGUID"])
            skin[name]["mesh_guid"] = rep_["meshAddress"]["m_AssetGUID"]
    materials_by_name = {o.peek_name(): o for o in u.objects(env, "Material")}
    print(f"skin {skin_name}: {skin}", flush=True)
    if skin:  # the skin decides which renderers are drawn
        renderers = [r for r in renderers if r.m_GameObject.read().m_Name in skin] or renderers
    for r in renderers:
        name = skin.get(r.m_GameObject.read().m_Name, {}).get("material")
        if name in materials_by_name:
            mats_by_renderer[id(r)] = materials_by_name[name]
    names = {r.m_GameObject.read().m_Name for r in renderers}
    for go, _ in u.walk(mdl):  # the body prefab's model holds parts the standalone model prefab lacks (Voidling eye, brain)
        c = u.component(go, "SkinnedMeshRenderer")
        if c is None or go.m_Name in names or not active_in_hierarchy(go):
            continue
        t_ = c.read_typetree()
        if not t_["m_Mesh"]["m_PathID"] or not t_.get("m_Enabled", 1):
            continue
        r = c.read()
        r._nbl_root = mdl
        renderers.append(r)
        names.add(go.m_Name)
        if skin.get(go.m_Name, {}).get("material") in materials_by_name:
            mats_by_renderer[id(r)] = materials_by_name[skin[go.m_Name]["material"]]
    # LOD duplicates (Grandparent GrandparentLowMesh carries matGrandparentOuterGlow: a flat white shell over the real mesh)
    renderers[:] = [r for r in renderers if not r.m_GameObject.read().m_Name.endswith("LowMesh")]
    mdl_paths = {u.path_of(go, mdl) for go, _ in u.walk(mdl)}
    for root_ in (model_root, mdl):  # rigid MeshRenderer parts on a bone (Mithrix head/shoulder armour and eye, pot lids)
        for go, _ in u.walk(root_):
            mr = u.component(go, "MeshRenderer")
            if mr is None or not active_in_hierarchy(go) or go.m_Name in names or "collision" in go.m_Name.lower()                     or re.search(r"_LOD[1-9]$|LowMesh$", go.m_Name):  # LOD groups: only the full-detail level is drawn
                continue
            if not mr.read_typetree().get("m_Enabled", 1):
                continue
            mesh_reader = None
            mf = u.component(go, "MeshFilter")
            if mf is not None:
                mesh_reader = resolve(mf, mf.read_typetree()["m_Mesh"])
            entry = skin.get(go.m_Name, {})
            if root_ is model_root and model_root is not mdl and not entry and u.path_of(go, model_root) not in mdl_paths:
                # only in the standalone model prefab, not in the body's model and not drawn by the skin: an authoring
                # leftover (Clay Dunestrider's ClayBossLidMesh floated 12 m beside the body)
                print(f"skipped rigid part {go.m_Name} (not part of the body's model)", flush=True)
                continue
            if mesh_reader is None and entry.get("mesh"):
                if entry.get("mesh_guid"):
                    load_dependencies(env, entry["mesh_guid"])
                mesh_reader = next((o for o in u.objects(env, "Mesh") if o.peek_name() == entry["mesh"]), None)
            if mesh_reader is None:
                continue
            mat_ = materials_by_name.get(entry.get("material")) if entry.get("material") else None
            if mat_ is None and mr.read().m_Materials:
                try:
                    mat_ = mr.read().m_Materials[0].deref()
                except Exception:
                    mat_ = None
            if go.m_Name.startswith(("spm", "bbSimple")) or (mat_ is not None and any(w in shader_name(mat_).lower() for w in ("speedtree", "grass", "billboard"))):
                continue  # environment foliage shaders (Stone Titan's plants) have no character-material equivalent
            part = RigidPart(go, mr.read(), mesh_reader, root_)
            renderers.append(part)
            names.add(go.m_Name)
            if entry.get("material") in materials_by_name:
                mats_by_renderer[id(part)] = materials_by_name[entry["material"]]
            print(f"rigid part {go.m_Name}", flush=True)
    child_locator = [(p["name"], p["transform"]) for p in mdl_scripts.get("ChildLocator", {}).get("transformPairs", [])]
    unit = world_scale() * float(cfg.get("model_scale", 1.0))
    if cfg.get("height_m"):
        probe = Rig(env, body, mdl, model_base, renderers, clip_paths, model_root=model_root, hover=0.0, scale=1.0)
        native = rest_height(probe, renderers, model_root)
        unit = float(cfg["height_m"]) / native
        print(f"size: RoR2 rest height {native:.2f} m -> {cfg['height_m']} m (x{unit:.3f})", flush=True)
    hover = float(cfg.get("hover_m", 0.0)) * unit
    if cfg.get("hover_bottom_m") is not None:
        # flyers: Nightreign NPCs stand on the ground, so the mesh is lifted until its lowest rest-pose point floats this
        # high (Vagrant: centred on its body origin, the hover_m lift still left its tentacles in the floor)
        probe = Rig(env, body, mdl, model_base, renderers, clip_paths, model_root=model_root, hover=0.0, scale=1.0)
        lo_, _ = rest_height(probe, renderers, model_root, bounds=True)
        hover = float(cfg["hover_bottom_m"]) - lo_ * unit
        print(f"hover: lowest point {lo_ * unit:.2f} m -> lift {hover:.2f} m (bottom {cfg['hover_bottom_m']} m)", flush=True)
    rig = Rig(env, body, mdl, model_base, renderers, clip_paths, model_root=model_root, hover=hover,
              scale=unit)
    skeleton = rig.skeleton_json()
    (out / "skeleton.json").write_text(json.dumps(skeleton, indent=1))
    rest_worlds = rig.world(rig.rest_local)
    _, rest_norm = rig.nr_locals(rest_worlds)

    # ---- meshes
    from UnityPy.helpers.MeshHelper import MeshHandler
    meshes, materials, textures = [], [], {}
    mdl_reader = u.component(mdl, "Animator")
    for smr in renderers:
        mesh = smr.m_Mesh.read()
        h = MeshHandler(mesh)
        h.process()
        go = smr.m_GameObject.read()
        root_ = getattr(smr, "_nbl_root", model_root)
        m_rend = rig.mdl_matrix @ u.world_matrix(go, stop=root_)
        bindposes = [] if isinstance(smr, RigidPart) else [u.unity_matrix(b) for b in mesh.m_BindPose]
        bone_index = [smr.attach(rig)] if isinstance(smr, RigidPart) else [rig.index[u.path_of(b.read().m_GameObject.read(), root_)] for b in smr.m_Bones]
        # The mesh is posed onto the skeleton's rest pose exactly as Unity's skinning draws it (bone world incl. scale x
        # bindpose), and the FLVER bind pose is the normalized rest pose. Using the mesh bindposes as the FLVER bind
        # pose instead detached parts whose bind scale differs from the rest scale (Beetle Queen legs x0.5, Mithrix
        # hammer/cloth x1.5-2): unit-scale bones then offset those vertices by the wrong amount.
        verts = np.c_[np.array(h.m_Vertices), np.ones(len(h.m_Vertices))]
        weights = h.m_BoneWeights or ([(1.0, 0.0, 0.0, 0.0)] * len(verts) if h.m_BoneIndices else None)  # single-bone meshes
        if bindposes and h.m_BoneIndices:
            skin_m = np.array([rest_worlds[bone_index[k]] @ bp for k, bp in enumerate(bindposes)])
            idx = np.array([(list(ix) + [0, 0, 0, 0])[:4] for ix in h.m_BoneIndices])
            wts = np.array([(list(ws) + [0, 0, 0, 0])[:4] for ws in weights], dtype=float)
            wts /= np.maximum(wts.sum(1, keepdims=True), 1e-9)
            per_vertex = np.einsum("nj,njab->nab", wts, skin_m[idx])
        else:
            per_vertex = np.broadcast_to(m_rend, (len(verts), 4, 4))
        pos = np.einsum("nab,nb->na", per_vertex, verts)[:, :3]
        lin = per_vertex[:, :3, :3]

        def directions(vecs, normal):
            if normal:  # inverse transpose (non-uniform bone scale)
                inv_t = np.transpose(np.linalg.inv(lin + np.eye(3) * 1e-12), (0, 2, 1))
                out = np.einsum("nab,nb->na", inv_t, vecs)
            else:
                out = np.einsum("nab,nb->na", lin, vecs)
            n = np.linalg.norm(out, axis=1, keepdims=True)
            return np.where(n > 1e-9, out / np.maximum(n, 1e-9), vecs)
        nrm = directions(np.array(h.m_Normals, dtype=float), True) if h.m_Normals else np.tile([0, 1, 0], (len(pos), 1))
        tan = np.array(h.m_Tangents, dtype=float) if h.m_Tangents else np.tile([1, 0, 0, 1], (len(pos), 1)).astype(float)
        tan = np.c_[directions(tan[:, :3], False), tan[:, 3]]
        uv = [(c_[0], 1.0 - c_[1]) for c_ in (h.m_UV0 or [(0, 0)] * len(pos))]  # DDS rows top-down (some props store 3-4 UV components)
        vcols = np.array(h.m_Colors, dtype=np.float32).reshape(len(pos), -1)[:, :4] if h.m_Colors and len(h.m_Colors) else None
        if vcols is not None and vcols.max() > 1.5:
            vcols = vcols / 255.0
        # 1/2/4 influences per vertex in Unity -> always 4 (zero-weight padding), normalized like Unity's skinning
        if h.m_BoneIndices:
            bi = [([bone_index[i] if w > 0 else 0 for i, w in zip(ix, ws)] + [0, 0, 0, 0])[:4] for ix, ws in zip(h.m_BoneIndices, weights)]
        else:
            bi = [[bone_index[0] if bone_index else 0, 0, 0, 0]] * len(pos)
        bw = wts.tolist() if bindposes and h.m_BoneIndices else [[1, 0, 0, 0]] * len(pos)
        tris = h.get_triangles()
        mat_readers = [resolve(mdl_reader, {"m_FileID": m.m_FileID, "m_PathID": m.m_PathID}) if not hasattr(m, "deref") else deref(env, m)
                       for m in smr.m_Materials]
        override = mats_by_renderer.get(id(smr))
        for s, faces in enumerate(tris):
            mat = override or (mat_readers[s] if s < len(mat_readers) else (mat_readers[-1] if mat_readers else None))
            if mat is None:
                continue
            name, tex, floats, colors = material_info(mat)
            entry = {"name": name, "albedo": None, "normal": None, "emissive": None, "cull": floats.get("_Cull", 2),
                     "alpha_cutoff": floats.get("_Cutoff") if floats.get("_EnableCutout", 0) else None}
            hg = floats.get("_SplatmapOn", 0) >= 0.5
            em_color = np.array(colors.get("_EmColor", (1.0, 1.0, 1.0, 1.0))[:3], dtype=np.float64)
            em_power = float(floats.get("_EmPower", 1.0))
            for slot, kind, role in (("_MainTex", "a", "albedo"), ("_NormalTex", "n", "normal"), ("_EmTex", "a", "emissive")):
                ptr = tex.get(slot)
                reader = resolve(mat, ptr) if ptr else None
                if reader is None:
                    continue
                if role == "emissive" and (em_power <= 0.0 or em_color.max() <= 0.0):
                    continue  # emission switched off in the material
                tname = tex_name(f"{cfg['dst']}_{reader.peek_name()}")
                if role == "albedo" and hg:  # baked per mesh part: splat blends / vertex tints depend on its geometry
                    tname = tex_name(f"{cfg['dst']}_{name}_{go.m_Name}")
                if role == "albedo" and cfg.get("bake_fresnel_average") and floats.get("_FEON", 0) >= 0.5:
                    tname = tex_name(f"{cfg['dst']}_{name}_fresnel_average")
                if tname not in textures:
                    img = texture_image(reader, normal=(kind == "n"))
                    if role == "albedo":
                        if hg:
                            used_v = sorted({v for f in faces for v in f})
                            remap_v = {v: i for i, v in enumerate(used_v)}
                            img = bake_hgstandard(img, mat, floats, [uv[v] for v in used_v], pos[used_v], nrm[used_v],
                                                  vcols[used_v] if vcols is not None else None,
                                                  [[remap_v[a], remap_v[b], remap_v[c]] for a, b, c in faces], unit)
                            print(f"baked RoR2 shader look into {tname}", flush=True)
                        img = lift_albedo(img)
                        if cfg.get("bake_fresnel_average") and floats.get("_FEON", 0) >= 0.5:
                            ramp_reader = resolve(mat, tex.get("_FresnelRamp"))
                            if ramp_reader is None:
                                raise ValueError(f"{name}: requested Fresnel bake but source ramp is unresolved")
                            img, gain = bake_fresnel_average(img, texture_image(ramp_reader),
                                                            float(floats.get("_FresnelPower", 1)),
                                                            float(floats.get("_FresnelBoost", 1)))
                            entry["fresnel_average"] = {"gain_linear": gain, "ramp": ramp_reader.peek_name(),
                                                        "limitation": "Angle-averaged albedo; view-dependent rim not reproduced"}
                            if key == "jellyfish" and em_power <= 0:
                                add_fresnel_fill(img, entry, textures, out)
                            print(f"baked source Fresnel average into {tname}: {gain}", flush=True)
                    if role == "emissive":  # Hopoo standard: emission = _EmTex x _EmColor x _EmPower (baked; the glow shader adds it)
                        img = bake_emission(img, em_color, em_power)
                        if img is None:
                            continue
                    textures[tname] = write_dds(img, out / "textures" / f"{tname}.dds", kind)
                entry[role] = tname
            # Clay also uses flow maps. Only the worm uses the lava height thresholds below.
            if key == "magmaworm" and floats.get("_FlowmapOn", 0) >= 0.5 and entry["albedo"]:  # Magma Worm: the lava look is all shader
                fl_name = tex_name(f"{cfg['dst']}_{name}_flow")
                if fl_name not in textures:
                    hr = resolve(mat, tex.get("_FlowHeightmap")) if tex.get("_FlowHeightmap") else None
                    fr = resolve(mat, tex.get("_FlowTex")) if tex.get("_FlowTex") else None
                    mr = resolve(mat, tex.get("_MainTex")) if tex.get("_MainTex") else None
                    if hr is not None and mr is not None:
                        alb, emi = bake_flowmap(texture_image(mr), texture_image(hr), texture_image(fr) if fr is not None else None,
                                                float(floats.get("_FlowTextureScaleFactor", 1.0)))
                        textures[fl_name] = write_dds(alb, out / "textures" / f"{fl_name}.dds", "a")
                        textures[fl_name + "_em"] = write_dds(emi, out / "textures" / f"{fl_name}_em.dds", "a")
                        print(f"baked RoR2 flowmap lava look into {fl_name} (+_em)", flush=True)
                if fl_name in textures:
                    entry["albedo"], entry["emissive"] = fl_name, fl_name + "_em"
            if entry["albedo"] is None:  # flat-colour shaders (Wisp mask): albedo from _Color
                from PIL import Image
                c = colors.get("_Color", (0.8, 0.8, 0.8, 1.0))
                rgb = tuple(int(255 * min(1.0, max(0.0, v)) ** (1 / 2.2)) for v in c[:3])
                tname = tex_name(f"{cfg['dst']}_{name}_color")
                if tname not in textures:
                    textures[tname] = write_dds(Image.new("RGBA", (16, 16), (*rgb, 255)), out / "textures" / f"{tname}.dds", "a")
                entry["albedo"] = tname
            if entry not in materials:
                materials.append(entry)
            used = sorted({v for f in faces for v in f})
            remap = {v: i for i, v in enumerate(used)}
            meshes.append({"material": materials.index(entry), "renderer": go.m_Name,
                           "positions": pos[used].round(6).tolist(), "normals": nrm[used].round(5).tolist(),
                           "tangents": tan[used].round(5).tolist(), "uvs": [uv[v] for v in used],
                           "bone_indices": [bi[v] for v in used], "bone_weights": [bw[v] for v in used],
                           "triangles": [[remap[a], remap[b], remap[c]] for a, b, c in faces]})

    # FLVER node bind pose = the normalized rest pose (the mesh above is posed onto it)
    bind_worlds = [np.eye(4)] + list(rest_norm[1:])
    nodes = []
    for i, path in enumerate(rig.bones):
        parent = -1 if i == 0 else rig.bone_parent(path)
        local = bind_worlds[i] if parent < 0 else np.linalg.inv(bind_worlds[parent]) @ bind_worlds[i]
        t, q, s = u.decompose(local)
        nodes.append({"name": rig.names[i], "parent": parent, "t": t.tolist(), "q": q.tolist(), "s": s.tolist()})

    # ---- dummies: child locator transforms and hit boxes (capsule end points along the box's longest axis)
    dummies, dummy_names = [], {}

    # The body prefab's model is a stripped prefab instance: its transforms can lose their parent chain (Beetle: 'Head'
    # has no parents there), which pinned every dummy / hit box to the root bone at a wrong spot. Resolve each object
    # through the complete standalone model prefab (same names), else by the nearest ancestor that is a skeleton bone.
    from collections import Counter
    counts_ = Counter(go_.m_Name for go_, _ in u.walk(model_root))
    standalone = {go_.m_Name: go_ for go_, _ in u.walk(model_root) if counts_[go_.m_Name] == 1}  # unique names only
    bone_by_name = {}
    for i_, path_ in enumerate(rig.bones):
        bone_by_name.setdefault(path_.rsplit("/", 1)[-1].lower(), i_)

    def full(go):
        twin = standalone.get(go.m_Name)
        return (twin, model_root) if twin is not None else (go, mdl)

    def attach_bone(go):
        g_, root_ = full(go)
        p = u.path_of(g_, root_)
        while p and p not in rig.index:
            p = p.rsplit("/", 1)[0] if "/" in p else ""
        if p:
            return rig.index[p]
        t = u.transform(g_)
        while True:  # by name up the (possibly cut) chain
            nm = t.m_GameObject.read().m_Name.lower()
            if nm in bone_by_name:
                return bone_by_name[nm]
            if t.m_Father.m_PathID == 0:
                return 0
            t = t.m_Father.read()

    def world_of(go):
        g_, root_ = full(go)
        return rig.mdl_matrix @ u.world_matrix(g_, stop=root_)

    def posed(go):
        """(bone, model-space matrix of go in the rig's rest pose): go's chain of local transforms below its nearest
        skeleton-bone ancestor, put on that bone's rest world. world_of() reads the object's world in whichever
        hierarchy full() resolved - the standalone model prefab is posed differently from the body's rig (Lemurian:
        head straight there, turned 90 deg in the rig / mesh bind pose), so MuzzleMouth and the bite hit box sat
        0.6 m beside the head on every clip (effects at the cheek, bites missing; 2026-11-15)."""
        g_, root_ = full(go)
        t = u.transform(g_)
        chain = np.eye(4)
        while True:
            p = u.path_of(t.m_GameObject.read(), root_)
            if p in rig.index:
                bone = rig.index[p]
                break
            if t.m_Father.m_PathID == 0:
                return attach_bone(go), world_of(go)
            chain = u.local_matrix(t) @ chain
            t = t.m_Father.read()
        return bone, rest_worlds[bone] @ chain

    for n, (name, ptr) in enumerate(child_locator):
        reader = resolve(mdl_reader, ptr)
        if reader is None:
            continue
        go = reader.read().m_GameObject.read()
        bone_, m = posed(go)
        fwd = m[:3, 2] / (np.linalg.norm(m[:3, 2]) or 1)
        up = m[:3, 1] / (np.linalg.norm(m[:3, 1]) or 1)
        did = 100 + n
        dummies.append({"id": did, "name": name, "bone": bone_, "position": m[:3, 3].tolist(),
                        "forward": fwd.tolist(), "up": up.tolist()})
        dummy_names[name] = did
    body_fx = []
    for go, _ in u.walk(mdl):  # the body prefab's model carries the body particle systems (wisp flames)
        is_leg = u.component(go, "LineRenderer") is not None and u.component(go, "ParticleSystem") is None
        if not active_in_hierarchy(go) or (u.component(go, "ParticleSystem") is None and not is_leg) or len(body_fx) >= 24:
            continue
        bone_, m = posed(go)
        did = 700 + len(body_fx)
        dummies.append({"id": did, "name": f"fx:{go.m_Name}", "bone": bone_, "position": m[:3, 3].tolist(),
                        "forward": [0, 0, 1], "up": [0, 1, 0]})
        body_fx.append({"dummy": did, "name": go.m_Name, "path": u.path_of(go, mdl), "material": skin.get(go.m_Name, {}).get("material"),
                        "kind": "leg" if is_leg else "particles"})
    hitbox_groups = []
    hb = 300
    for group in [g for k, g in [("HitBoxGroup", mdl_scripts.get("HitBoxGroup"))] if g] + []:
        pass
    for go, _ in u.walk(mdl):
        for reader in [p.deref() for p in u.components(go) if _is_script(p, "HitBoxGroup")]:
            g = reader.read_typetree()
            boxes = []
            for ptr in g["hitBoxes"]:
                hr = resolve(reader, ptr)
                if hr is None:
                    continue
                hgo = hr.read().m_GameObject.read()
                bone, m = posed(hgo)
                axes = m[:3, :3]
                size = np.linalg.norm(axes, axis=0)  # unit cube scaled by the transform
                k = int(np.argmax(size))
                half_len = size[k] / 2
                radius = float(np.sqrt(sum(size[j] ** 2 for j in range(3) if j != k)) / 2)
                d = axes[:, k] / size[k]
                c = m[:3, 3]
                a_id, b_id = hb, hb + 1
                hb += 2
                for did, p in ((a_id, c - d * max(0.0, half_len - radius)), (b_id, c + d * max(0.0, half_len - radius))):
                    dummies.append({"id": did, "name": f"{g['groupName']}:{hgo.m_Name}", "bone": bone, "position": p.tolist(),
                                    "forward": [0, 0, 1], "up": [0, 1, 0]})
                boxes.append({"dummies": [a_id, b_id], "radius": round(radius, 4), "box_size": size.round(4).tolist()})
            hitbox_groups.append({"name": g["groupName"], "boxes": boxes})
    # Beam ends (roster "beam_dummies": {"EyeMuzzle": 80}): a second dummy L m along the muzzle's forward on the same
    # bone, so a hit capsule between both follows a sweeping beam (Voidling SpinBeamAttack: a 400-unit beam carried by
    # the spinning head; it was a thin homing bullet aimed at the player)
    for n_, (mname, length) in enumerate(sorted(cfg.get("beam_dummies", {}).items())):
        src_ = next((d_ for d_ in dummies if d_["name"] == mname), None)
        if src_ is None:
            print(f"beam dummy: no muzzle {mname}", flush=True)
            continue
        end_ = (np.array(src_["position"]) + np.array(src_["forward"]) * float(length)).tolist()
        dummies.append({"id": 400 + n_, "name": f"{mname}:BeamEnd", "bone": src_["bone"], "position": end_,
                        "forward": src_["forward"], "up": src_["up"]})
        dummy_names[f"{mname}:BeamEnd"] = 400 + n_
    strider = strider_legs(mdl, mdl_scripts, posed, rig, unit, skin, dummies)
    if strider:  # the DLL draws the legs (procedural feet + bezier lines): the overlay line copies go
        body_fx = [b for b in body_fx if b["kind"] != "leg"]
    model = {"dst": cfg["dst"], "nodes": nodes, "meshes": meshes, "materials": materials, "textures": textures,
             "dummies": dummies, "dummy_names": dummy_names, "model_scale": rig.scale, "nr_scale": unit, "body_fx": body_fx, "model_prefab": model_root.m_Name,
             "strider_legs": strider}
    (out / "model.json").write_text(json.dumps(model))

    # ---- animator controller states -> clip ids
    controller = parse_controller(ct, decoded)
    clip_ids = assign_clip_ids(controller, decoded)
    (out / "controller.json").write_text(json.dumps(controller, indent=1))

    # ---- clips
    manifest, clip_meta = [], {}
    paths = rig.bones
    locator = [(d["id"], d["bone"], np.linalg.inv(rest_norm[d["bone"]]) @ np.array([*d["position"], 1.0])) for d in dummies]
    tracks = {}

    def track(anim_id, normed_frames):
        # ChildLocator / effect points at 10 Hz; hit box ends (300-699: RoR2 HitBoxGroup boxes, beam ends) every frame -
        # the DLL runs RoR2's OverlapAttack against them (lab::Ror2Controller hits), as RoR2 does each FixedUpdate
        def every(did):
            return 1 if 300 <= did < 700 else 3
        tracks[anim_id] = {str(did): {"dt": round(every(did) / FPS, 4), "p": [[round(float(x), 3) for x in (normed_frames[f][bone] @ local)[:3]]
                                                                              for f in range(0, len(normed_frames), every(did))]}
                           for did, bone, local in locator}

    def locals_at(c, t):
        sample = c.sample(t) if c is not None else {}
        out_ = {}
        for path in paths[1:]:
            rp, rq, rs = u.local_trs(rig.tr[path])
            p_, q_, s_ = sample.get(path, (None, None, None))
            out_[path] = u.trs(p_ or rp, q_ or rq, s_ or rs)
        return out_
    def turning(c):
        """Root-rotation turn clips (RoR2 CharacterDirection.driveFromRootRotation: Beetle Queen / Grandparent
        TurnLeft90 ...): their motion is a yaw without travel, which the translation test below would drop."""
        return c is not None and c.name.split("|")[-1].lower().startswith("turn") and c in turn_clips

    def root_motion_frames(c, n):
        """Per-frame model-space transform of the clip's extracted root motion relative to frame 0 (horizontal
        translation + yaw about the moving root), or None when the clip has no horizontal root motion (turn clips:
        none and no yaw)."""
        motion_ = [c.motion(min(c.duration, f / FPS)) for f in range(n)]
        if not any(m is not None for m in motion_):
            return None
        moves = any(m and abs(m[0][2]) + abs(m[0][0]) > 1e-4 for m in motion_)
        yaws = turning(c) and any(m and abs(2 * math.atan2(m[1][1], m[1][3]) - 2 * math.atan2(motion_[0][1][1], motion_[0][1][3])) > 1e-3
                                  for m in motion_ if motion_[0])
        if not moves and not yaws:
            return None
        lin = rig.mdl_matrix[:3, :3]
        rot = lin / rig.scale
        def yaw_matrix(q):
            x, y, z, w = q
            r_u = np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
                            [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
                            [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]])
            return rot @ r_u @ np.linalg.inv(rot)
        t0, q0 = motion_[0]
        c0 = lin @ np.array(t0)
        r0 = yaw_matrix(q0)
        out_ = []
        for m in motion_:
            ct = lin @ np.array(m[0])
            r_rel = yaw_matrix(m[1]) @ r0.T
            a = math.atan2(r_rel[0, 2], r_rel[2, 2])
            ry = np.array([[math.cos(a), 0, math.sin(a)], [0, 1, 0], [-math.sin(a), 0, math.cos(a)]])
            pivot0 = np.array([c0[0], 0.0, c0[2]])
            pivot_t = np.array([ct[0], 0.0, ct[2]])
            mtx = np.eye(4)
            mtx[:3, :3] = ry
            mtx[:3, 3] = pivot_t - ry @ pivot0
            out_.append(mtx)
        return out_

    turn_clips = [decoded[x["clip"]] for layer in controller["layers"] if layer["name"] == "Body" for st in layer["states"]
                  if st["name"].lower().startswith("turn") for x in st["clips"] if x["clip"] < len(decoded)]
    for index, c in enumerate(decoded):
        if c is None or index not in clip_ids:
            continue
        anim_id = clip_ids[index]
        n = max(2, int(round(c.duration * FPS)) + 1)
        frames, floats, motion, normed_frames = [], [], [], []
        scale_dev = 0.0  # largest animated bone-scale change vs the rest pose (dropped: Havok tracks keep unit scale)
        rest_scales = [np.cbrt(abs(np.linalg.det(w[:3, :3]))) for w in rest_worlds]
        extract = root_motion_frames(c, n)
        for f in range(n):
            t = min(c.duration, f / FPS)
            sample = c.sample(t)
            locals_ = {}
            for path in paths[1:]:
                rp, rq, rs = u.local_trs(rig.tr[path])
                p, q, s = sample.get(path, (None, None, None))
                locals_[path] = u.trs(p or rp, q or rq, s or rs)
            worlds = rig.world(locals_)
            if extract is not None:
                # Unity removes the extracted root motion (RootT / RootQ) from the pose: the skeleton stays on the body
                # and the motion moves the GameObject. Without this the bones drift a full stride ahead of the
                # character controller and snap back every loop (RoR2 reference lab: Golem chest stays within 0.4 m
                # of its body while walking; the raw curves drift 3.45 m per cycle).
                undo = np.linalg.inv(extract[f])
                worlds = [worlds[0]] + [undo @ w for w in worlds[1:]]
            for i in range(1, len(worlds)):
                if rest_scales[i] > 1e-6:
                    scale_dev = max(scale_dev, abs(np.cbrt(abs(np.linalg.det(worlds[i][:3, :3]))) / rest_scales[i] - 1))
            nl, normed = rig.nr_locals(worlds)
            frames.append(nl)
            normed_frames.append(normed)
            floats.append(c.floats(t))
            motion.append(c.motion(t))
        root_motion = None
        if extract is not None or (any(m is not None for m in motion) and any(abs(m[0][2]) + abs(m[0][0]) > 1e-4 for m in motion if m)):
            # RootT is in the animator (mdl) space with the model scale applied by Unity at runtime
            base = motion[0]
            root_motion = []
            for m in motion:
                v = rig.mdl_matrix[:3, :3] @ np.array(m[0]) / 1.0
                v0 = rig.mdl_matrix[:3, :3] @ np.array(base[0])
                d = v - v0
                yaw = 2 * math.atan2(m[1][1], m[1][3]) - 2 * math.atan2(base[1][1], base[1][3])
                root_motion.append([float(d[0]), 0.0, float(d[2]), float(-yaw)])
        encoded = encode_clip(frames, FPS, anim_id, cfg["dst"], root_motion=root_motion)
        encoded["source_entry"] = c.name
        (out / "clips" / f"{anim_id}.json").write_text(json.dumps(encoded))
        windows = {}
        for name in (floats[0].keys() if floats else []):
            active = [f / FPS for f in range(n) if floats[f][name] > 0.1]
            if active:
                windows[name] = [round(active[0], 4), round(active[-1], 4)]
        clip_meta[anim_id] = {"name": c.name, "duration": c.duration, "loop": c.loop, "windows": windows, "scale_dev": round(float(scale_dev), 3),
                              "events": c.events, "root_motion_m": [round(x, 3) for x in root_motion[-1][:3]] if root_motion else None}
        if turning(c) and root_motion:
            # the turn's yaw over the clip (radians, Nightreign sign as the root motion), 30 Hz: the DLL turns the body
            # along it while the clip plays (the engine's facing write would fight a native root rotation)
            clip_meta[anim_id]["turn_yaw"] = [round(m[3], 4) for m in root_motion]
        manifest.append({"anim_id": anim_id, "duration": encoded["duration"], "source_entry": c.name + ".anim", "status": "ok"})
        track(anim_id, normed_frames)
    # Additive gesture layers (RoR2 plays attack gestures on top of whatever the legs do): bake each clip of an
    # additive layer over the idle pose and over the forward run cycle. Unity additive: local rotation base * ref^-1 * clip,
    # translation base + (clip - ref); the reference is the clip's first frame.
    by_index = {i: clip_ids[i] for i in clip_ids}
    loco_clip = {}
    for layer in controller["layers"]:
        for st in layer["states"]:
            names = [n or "" for n in st.get("clip_names", [])]
            if layer["name"] == "Body" and st["name"] in ("Idle",) and st["clips"]:
                loco_clip.setdefault("idle", st["clips"][0]["clip"])
            if layer["name"] == "Body" and st["name"] in ("Run", "Walk", "Sprint", "Fly") and st["clips"]:
                fwd = [x["clip"] for x, n in zip(st["clips"], names) if "forward" in n.lower()]
                loco_clip.setdefault("run", (fwd or [st["clips"][0]["clip"]])[0])
                # the blend tree's other directions: RoR2 plays attack gestures over whatever the legs do, so a strafing
                # or backing-off body keeps walking under its attack (2026-11-19, "a lot of hovering": gestures only
                # existed over the forward run and strafing bodies slid in the standing pose). A clip named for one
                # direction wins over a diagonal; a direction without its own cycle has none (the DLL stops the body).
                if st["name"] in ("Run", "Walk", "Fly"):
                    for key_, words in (("run_back", ("backward", "back")), ("run_left", ("left",)), ("run_right", ("right",))):
                        cands = [(sum(w in n.lower().rsplit("|", 1)[-1] for w in ("forward", "backward", "back", "left", "right")), x["clip"])
                                 for x, n in zip(st["clips"], names) if any(w in n.lower().rsplit("|", 1)[-1] for w in words)]
                        if cands and key_ not in loco_clip:
                            loco_clip[key_] = sorted(cands)[0][1]
            # always-on additive layers (breathing, Vagrant legs / hull sway, Jellyfish swim): one looping state, not a
            # gesture / reaction / aim / pose layer; all of them play over the idle
            if (layer.get("additive") and st["clips"] and len([s_ for s_ in layer["states"] if s_.get("clips")]) == 1
                    and any(w in layer["name"] for w in ("Idle", "Swim", "Legs", "Hull", "Breath"))):
                loco_clip.setdefault("breath", [])
                if st["clips"][0]["clip"] not in loco_clip["breath"]:
                    loco_clip["breath"].append(st["clips"][0]["clip"])
    next_comp = max([m["anim_id"] for m in manifest] + [3000]) + 1
    composites = {}

    def bake(anim_id, name, n, pose, base_clip=None):
        """base_clip: the locomotion clip under the composite. Its extracted root motion (RootT / RootQ) is removed
        from the pose as for the clip itself: the bones stay on the body. Without it every gesture over the run drifted
        a full stride ahead of its capsule (Lemurian bite / fireball over run: mouth 3 m ahead after 0.8 s, the model's
        ragdoll shoved the player and the mouth effects flew ahead of the head, 2026-11-15)."""
        ext, ext_n = None, 0
        if base_clip is not None and base_clip.duration > 1e-3:
            ext_n = max(2, int(round(base_clip.duration * FPS)) + 1)
            ext = root_motion_frames(base_clip, ext_n)
        frames_, normed_ = [], []
        for f in range(n):
            worlds_ = rig.world(pose(f / FPS))
            if ext is not None:
                undo = np.linalg.inv(ext[min(ext_n - 1, int(round(((f / FPS) % base_clip.duration) * FPS)))])
                worlds_ = [worlds_[0]] + [undo @ w for w in worlds_[1:]]
            nl_, normed = rig.nr_locals(worlds_)
            frames_.append(nl_)
            normed_.append(normed)
        enc = encode_clip(frames_, FPS, anim_id, cfg["dst"])
        enc["source_entry"] = name
        (out / "clips" / f"{anim_id}.json").write_text(json.dumps(enc))
        manifest.append({"anim_id": anim_id, "duration": enc["duration"], "source_entry": name, "status": "ok"})
        track(anim_id, normed_)
        return enc["duration"]

    def additive_over(b, clip, ref, t):
        g = clip.sample(t)
        for path, (p_, q_, s_) in g.items():
            if path not in b or path not in ref:
                continue
            rp, rq, rs = ref[path]
            bt, bq, bs = u.decompose(b[path])
            t_ = bt + (np.array(p_) - np.array(rp)) if p_ is not None and rp is not None else bt
            q2 = bq
            if q_ is not None and rq is not None:
                q2 = _qmul(bq, _qmul(_qinv(np.array(rq)), np.array(q_)))
            b[path] = u.trs(tuple(t_), tuple(q2), tuple(bs))
        return b

    def additive(base, clip, ref):
        def pose(t):
            b = locals_at(decoded[base] if base is not None else None, (t % max(decoded[base].duration, 1e-3)) if base is not None and decoded[base] else 0.0)
            return b if clip is None else additive_over(b, clip, ref, min(t, clip.duration))
        return pose

    breaths = [decoded[b] for b in loco_clip.get("breath", []) if b < len(decoded) and decoded[b]]
    if loco_clip.get("idle") is not None and breaths:
        n = max(2, int(round(max(b.duration for b in breaths) * FPS)) + 1)

        def breathing(t):
            pose = additive(loco_clip["idle"], None, None)(t)
            for b in breaths:  # each layer loops on its own length (Unity additive layers sum their deltas)
                pose = additive_over(pose, b, b.sample(0.0), t % max(b.duration, 1e-3))
            return pose
        dur = bake(next_comp, "Idle + additive idle layers", n, breathing, base_clip=decoded[loco_clip["idle"]] if loco_clip["idle"] < len(decoded) else None)
        clip_meta[next_comp] = {"name": "Idle (breathing)", "duration": dur, "loop": True, "windows": {}, "events": [], "composite": {"of": None, "base": "idle"}}
        composites["idle_loop"] = next_comp
        next_comp += 1
    def override_over(b, clip, t):
        """Unity override layer: the bones the clip animates take its local transform (an arm-only override - Imp
        DoubleSlash - swings the arms over whatever the body does)."""
        for path, (p_, q_, s_) in clip.sample(t).items():
            if path not in b:
                continue
            bt, bq, bs = u.decompose(b[path])
            b[path] = u.trs(tuple(p_) if p_ is not None else tuple(bt), tuple(q_) if q_ is not None else tuple(bq), tuple(bs))
        return b

    # RoR2 often plays one attack state on two gesture layers at once: "Gesture, Override" (arms) and "Gesture,
    # Additive" (body twist). The composite carries both (2026-10-12: the Imp slashed with its shoulders - only the
    # additive half was baked); override-only gestures (Vagrant, Imp Overlord, Elder Lemurian) get composites too.
    overrides = {}
    for layer in controller["layers"]:
        if layer["name"].startswith("Gesture") and not layer.get("additive"):
            for st in layer["states"]:
                ci = st["clips"][0]["clip"] if st["clips"] else None
                if ci is not None and ci < len(decoded) and decoded[ci] and ci in by_index:
                    overrides.setdefault(st["name"], ci)
    paired = set()
    gesture_jobs = []
    for layer in controller["layers"]:
        if not layer.get("additive") or not layer["name"].startswith(("Gesture", "Flinch", "Impact")):
            continue
        for st in layer["states"]:
            for x in st["clips"]:
                ov_ci = overrides.get(st["name"]) if layer["name"].startswith("Gesture") else None
                if ov_ci is not None:
                    paired.add(st["name"])
                gesture_jobs.append((layer["name"], x["clip"], ov_ci))
    for name_, ov_ci in overrides.items():
        if name_ not in paired:
            gesture_jobs.append(("Gesture, Override", ov_ci, None))
    for lname, ci, ov_ci in gesture_jobs:
        bases = ("idle", "run", "run_back", "run_left", "run_right") if lname.startswith("Gesture") else ("idle",)
        c = decoded[ci] if ci < len(decoded) else None
        if c is None or ci not in by_index:
            continue
        oc = decoded[ov_ci] if ov_ci is not None else None
        n = max(2, int(round(max(c.duration, oc.duration if oc else 0) * FPS)) + 1)
        ref = c.sample(0.0)
        is_override = lname.startswith("Gesture") and not any(L["name"] == lname and L.get("additive") for L in controller["layers"])
        for base_key in bases:
            base = loco_clip.get(base_key)
            if base is None or (by_index[ci], base_key) in composites:
                continue

            def pose(t, base=base, c=c, ref=ref, oc=oc, is_override=is_override):
                b = additive(base, None, None)(t)
                if is_override:
                    return override_over(b, c, min(t, c.duration))
                if oc is not None:
                    b = override_over(b, oc, min(t, oc.duration))
                return additive_over(b, c, ref, min(t, c.duration))
            dur = bake(next_comp, f"{c.name}{' + ' + oc.name if oc else ''} over {base_key}", n, pose, base_clip=decoded[base] if base < len(decoded) else None)
            w = clip_meta.get(by_index[ci], {}).get("windows", {})
            clip_meta[next_comp] = {"name": f"{c.name} + {base_key}", "duration": dur, "loop": False, "windows": w, "events": [],
                                    "composite": {"of": by_index[ci], "base": base_key}}
            composites[(by_index[ci], base_key)] = next_comp
            next_comp += 1
    # Scrubbed layers (roster "scrubbed_layers"): RoR2 drives some additive states by an animator parameter instead of
    # time - Voidling HeadSpin.HeadYaw has speed 0 and its normalized time is headSpinCycle, which the spin-beam states
    # set from their revolutionsCurve. Baked over the attack's body clip with that curve, the head really turns and the
    # beam on its eye sweeps the arena (the converted attack stood still, "his body has no animations", 2026-10-22).
    scrubbed = {}
    for sc in cfg.get("scrubbed_layers", []):
        base_i = next((i for i, c in enumerate(decoded) if c and c.name == sc["base"]), None)
        lay_i = next((i for i, c in enumerate(decoded) if c and c.name == sc["layer"]), None)
        if base_i is None or lay_i is None:
            print(f"scrubbed layer {sc['state']}: clip not found ({sc['base']} / {sc['layer']})", flush=True)
            continue
        lay, dur, keys = decoded[lay_i], float(sc["duration"]), sc["curve"]

        def cycles(x, keys=keys):  # piecewise-linear RoR2 AnimationCurve keys [[time 0..1, value]...]
            if x <= keys[0][0]:
                return keys[0][1]
            for (t0, v0), (t1, v1) in zip(keys, keys[1:]):
                if x <= t1:
                    return v0 + (v1 - v0) * (x - t0) / max(1e-6, t1 - t0)
            return keys[-1][1]

        def pose(t, base_i=base_i, lay=lay, ref=lay.sample(0.0), dur=dur, cycles=cycles):
            b = additive(base_i, None, None)(t)
            return additive_over(b, lay, ref, (cycles(t / dur) % 1.0) * lay.duration)
        d_ = bake(next_comp, f"{decoded[base_i].name} + {lay.name} scrubbed ({sc['state']})", int(round(dur * FPS)) + 1, pose)
        clip_meta[next_comp] = {"name": f"{decoded[base_i].name} + {lay.name} ({sc['state']})", "duration": d_, "loop": False,
                                "windows": {}, "events": [], "composite": {"of": None, "base": "scrubbed"}}
        scrubbed[sc["state"]] = next_comp
        next_comp += 1
    (out / "composites.json").write_text(json.dumps({"idle_loop": composites.get("idle_loop"),
                                                     "gestures": {f"{k[0]}:{k[1]}": v for k, v in composites.items() if isinstance(k, tuple)},
                                                     "scrubbed": scrubbed}, indent=1))
    # Procedural locomotion (Magma Worm): baked clips appended as controller states of a "Worm" layer.
    # Voidling: StriderLegController + CCD IK legs baked into a walk cycle (ror2_strider_walk), same appending path.
    if cfg.get("worm") or cfg.get("strider_walk"):
        rest_w = {i: rest_norm[i] for i in range(len(rig.bones))}
        if cfg.get("worm"):
            import ror2_worm
            wcfg = cfg["worm"]
            names = [rig.names.index(n) for n in wcfg["chain"]]
            synth = ror2_worm.synth(rest_w, names, FPS, wcfg.get("speed", 12.0), wcfg.get("wavelength", 24.0),
                                    wcfg.get("amplitude", 3.0), wcfg.get("depth", -1.0), unit=unit, roll=float(wcfg.get("roll_deg", 0.0)))
        else:
            import ror2_strider_walk
            synth = ror2_strider_walk.synth(rest_w, list(rig.names), FPS, cfg["strider_walk"], unit=unit)
        next_id = max([m["anim_id"] for m in manifest] + [3000]) + 1
        worm_states = []
        rest_locals = []
        for i, path in enumerate(rig.bones):
            parent = -1 if i == 0 else rig.bone_parent(path)
            rest_locals.append(rest_norm[i] if parent < 0 else np.linalg.inv(rest_norm[parent]) @ rest_norm[i])
        for name, (wframes, root_motion, markers) in synth.items():
            frames = []
            for world_set in wframes:
                worlds = []
                for i, path in enumerate(rig.bones):
                    parent = -1 if i == 0 else rig.bone_parent(path)
                    worlds.append(world_set[i] if i in world_set else (rest_locals[i] if parent < 0 else worlds[parent] @ rest_locals[i]))
                nl = []
                for i, path in enumerate(rig.bones):
                    parent = -1 if i == 0 else rig.bone_parent(path)
                    local = worlds[i] if parent < 0 else np.linalg.inv(worlds[parent]) @ worlds[i]
                    t, q, sc = u.decompose(local)
                    nl.append((tuple(map(float, t)), tuple(map(float, q)), (1.0, 1.0, 1.0)))
                frames.append(nl)
            anim_id = next_id
            next_id += 1
            encoded = encode_clip(frames, FPS, anim_id, cfg["dst"], root_motion=root_motion)
            encoded["source_entry"] = name
            (out / "clips" / f"{anim_id}.json").write_text(json.dumps(encoded))
            clip_meta[anim_id] = {"name": name, "duration": encoded["duration"], "loop": name in ("WormTravel", "WormIdle", "StriderWalk"),
                                  "windows": {}, "events": [], "markers": markers,
                                  "root_motion_m": [round(x, 3) for x in root_motion[-1][:3]] if root_motion else None}
            manifest.append({"anim_id": anim_id, "duration": encoded["duration"], "source_entry": name + ".synth", "status": "ok"})
            worm_states.append({"name": name, "path": name, "speed": 1.0, "speed_param": None, "loop": False, "clips": [], "clip_names": [name], "clip_ids": [anim_id]})
        controller["layers"].insert(0, {"name": "Worm" if cfg.get("worm") else "Strider", "states": worm_states})
        (out / "controller.json").write_text(json.dumps(controller, indent=1))
    (out / "clips" / "manifest.json").write_text(json.dumps({"clips": manifest}, indent=1))
    rest_dummies = {str(did): [round(float(x), 3) for x in (rest_norm[bone] @ local)[:3]] for did, bone, local in locator}
    (out / "dummy_tracks.json").write_text(json.dumps({"rest": rest_dummies, "clips": {str(k): v for k, v in tracks.items()}}))
    (out / "clips.json").write_text(json.dumps(clip_meta, indent=1))

    # ---- gameplay data
    gameplay = gameplay_data(env, cfg, body, body_scripts, mdl_scripts, hitbox_groups, dummy_names)
    (out / "gameplay.json").write_text(json.dumps(gameplay, indent=1, default=str))
    print(f"{key}: {len(rig.bones)} bones, {len(meshes)} meshes, {len(textures)} textures, {len(manifest)} clips, "
          f"{len(dummies)} dummies, {len(gameplay['skills'])} skills, {len(gameplay['ai'])} AI drivers")
    return out


def _is_script(ptr, name):
    try:
        r = ptr.deref()
        return r.type.name == "MonoBehaviour" and u.script_name(r.read()) == name
    except Exception:
        return False


# Animator parameter names by Animator.StringToHash (CRC32): some controllers' name tables (m_TOS) lack the hash of a
# state's speed multiplier parameter (Clay Dunestrider's Run is driven by walkSpeed).
KNOWN_PARAMS = {zlib.crc32(n.encode()): n for n in ("walkSpeed", "mainRootPlaybackRate", "flyRate", "forwardSpeed", "rightSpeed",
                                                    "upSpeed", "aimWeight", "isMoving", "isSprinting", "isGrounded")}


def parse_controller(ct, decoded):
    tos = {**KNOWN_PARAMS, **{h: p for h, p in ct["m_TOS"]}}
    c = ct["m_Controller"]
    layers = []
    for li, layer in enumerate(c["m_LayerArray"]):
        layer = layer["data"] if "data" in layer else layer
        sm = c["m_StateMachineArray"][layer["m_StateMachineIndex"]]
        sm = sm["data"] if "data" in sm else sm
        states = []
        for st in sm["m_StateConstantArray"]:
            st = st["data"] if "data" in st else st
            clips = []
            for bt in st["m_BlendTreeConstantArray"]:
                bt = bt["data"] if "data" in bt else bt
                for node in bt["m_NodeArray"]:
                    node = node["data"] if "data" in node else node
                    if node["m_ClipID"] >= 0 and node["m_ClipID"] != 4294967295:
                        clips.append({"clip": node["m_ClipID"], "threshold": node.get("m_Threshold"),
                                      "position": node.get("m_BlendEventArrayConstant") and None})
            states.append({"name": tos.get(st["m_NameID"], f"#{st['m_NameID']}"), "path": tos.get(st["m_FullPathID"], ""),
                           "speed": st["m_Speed"], "speed_param": tos.get(st["m_SpeedParamID"], None) if st.get("m_SpeedParamID") else None,
                           "loop": bool(st.get("m_Loop", 0)), "clips": clips,
                           "clip_names": [decoded[x["clip"]].name if x["clip"] < len(decoded) and decoded[x["clip"]] else None for x in clips]})
        layers.append({"name": tos.get(layer["m_Binding"], f"layer{li}"), "states": states,
                       "additive": layer.get("(int&)m_LayerBlendingMode", layer.get("m_LayerBlendingMode", 0)) == 1})
    return {"layers": layers}


ROLE_IDS = {"idle": 0, "walk": 5000, "run": 5010, "turn_l": 5400, "turn_r": 5401, "death": 10000, "spawn": 20000}


def assign_clip_ids(controller, decoded):
    """Unique Nightreign ids: 3000+ in controller order (roles are mapped by the builder, not by id)."""
    ids, nxt = {}, 3000
    order = []
    for layer in controller["layers"]:
        for st in layer["states"]:
            for c in st["clips"]:
                if c["clip"] not in order:
                    order.append(c["clip"])
    order += [i for i in range(len(decoded)) if i not in order]
    for i in order:
        if i < len(decoded) and decoded[i] is not None:
            ids[i] = nxt
            nxt += 1
    for layer in controller["layers"]:
        for st in layer["states"]:
            st["clip_ids"] = [ids.get(c["clip"]) for c in st["clips"]]
    return ids


def gameplay_data(env, cfg, body, body_scripts, mdl_scripts, hitbox_groups, dummy_names):
    cb = body_scripts.get("CharacterBody", {})
    stats = {k: cb.get(k) for k in ("baseMaxHealth", "levelMaxHealth", "baseDamage", "levelDamage", "baseMoveSpeed", "baseArmor",
                                    "baseAttackSpeed", "baseAcceleration", "baseJumpPower", "bodyFlags", "baseNameToken")}
    capsule = None
    cap = u.component(body, "CapsuleCollider")
    if cap is not None:
        c = cap.read_typetree()
        capsule = {"radius": c["m_Radius"], "height": c["m_Height"], "center": [c["m_Center"]["x"], c["m_Center"]["y"], c["m_Center"]["z"]]}
    else:
        sph = u.component(body, "SphereCollider")
        if sph is not None:
            c = sph.read_typetree()
            capsule = {"radius": c["m_Radius"], "height": 2 * c["m_Radius"], "center": [c["m_Center"]["x"], c["m_Center"]["y"], c["m_Center"]["z"]]}
    # skills: GenericSkill slots -> SkillFamily -> SkillDef -> entity state
    skills = []
    for go, _ in u.walk(body):
        for ptr in u.components(go):
            if not _is_script(ptr, "GenericSkill"):
                continue
            reader = ptr.deref()
            gs = reader.read_typetree()
            fam = resolve(reader, gs.get("_skillFamily"))
            defs = []
            if fam is not None:
                ft = fam.read_typetree()
                for v in ft["variants"]:
                    sd = resolve(fam, v["skillDef"])
                    if sd is not None:
                        st = sd.read_typetree()
                        defs.append({"name": st["m_Name"], "skill_name": st.get("skillName"), "state": st["activationState"].get("_typeName", ""),
                                     "machine": st["activationStateMachineName"], "cooldown": st["baseRechargeInterval"],
                                     "stock": st["baseMaxStock"]})
            skills.append({"slot_name": gs.get("skillName") or gs["m_Name"], "family": fam.peek_name() if fam else None, "defs": defs})
    locator = body_scripts.get("SkillLocator", {})
    slot_ptrs = {k: locator.get(k) for k in ("primary", "secondary", "utility", "special")}
    slots = {}
    for k, ptr in slot_ptrs.items():
        if ptr and ptr.get("m_PathID"):
            for s in skills:
                pass
            slots[k] = ptr["m_PathID"]
    # map slot -> skill via GenericSkill object path ids
    for go, _ in u.walk(body):
        for ptr in u.components(go):
            if _is_script(ptr, "GenericSkill"):
                pid = ptr.deref().path_id
                for k, v in slots.items():
                    if v == pid:
                        gs = ptr.deref().read_typetree()
                        for s in skills:
                            if s["slot_name"] == (gs.get("skillName") or gs["m_Name"]):
                                s["slot"] = k
    # AI drivers on the master prefab
    ai = []
    base_ai = {}
    master_name = cfg.get("master")
    if master_name:
        master = u.find_prefab(env, master_name)
        for go, _ in u.walk(master):
            for ptr in u.components(go):
                if _is_script(ptr, "AISkillDriver"):
                    reader = ptr.deref()
                    d = reader.read_typetree()
                    entry = {k: v for k, v in d.items() if isinstance(v, (int, float, str)) and k not in ("m_Enabled",)}
                    req = resolve(reader, d.get("requiredSkill"))
                    entry["requiredSkill"] = (req.read_typetree().get("skillName") or req.peek_name()) if req is not None else None
                    nxt = resolve(reader, d.get("nextHighPriorityOverride"))
                    entry["nextHighPriorityOverride"] = nxt.read_typetree().get("customName") if nxt is not None else None
                    ai.append(entry)
                    nxt = d.get("nextHighPriorityOverride")
                elif _is_script(ptr, "BaseAI") or _is_script(ptr, "VultureAI") or _is_script(ptr, "BrotherAI"):
                    # RoR2 BaseAI aim (UpdateBodyAim: SmoothDampQuaternion toward the target's bullseye) and full-vision
                    d = ptr.deref().read_typetree()
                    base_ai = {k: d[k] for k in ("aimVectorDampTime", "aimVectorMaxSpeed", "fullVision", "neverRetaliateFriendlies",
                                                 "enemyAttentionDuration", "desiredSpawnNodeGraphType") if k in d}
    # entity state configurations in the loaded bundles (designer-tuned fields)
    configs = {}
    for o in u.objects(env, "MonoBehaviour"):
        try:
            mb = o.read()
            if u.script_name(mb) != "EntityStateConfiguration":
                continue
            t = o.read_typetree()
        except Exception:
            continue
        fields = {}
        for f in t["serializedFieldsCollection"]["serializedFields"]:
            v = f["fieldValue"]
            ref = v.get("objectValue", {})
            val = v.get("stringValue")
            if ref and ref.get("m_PathID"):
                target = resolve(o, ref)
                val = {"object": target.peek_name() if target else None, "type": target.type.name if target else None,
                       "path_id": ref["m_PathID"]}
            elif isinstance(val, str) and re.fullmatch(r"[0-9a-f]{32}", val):
                # RoR2 2025+ builds store many state prefabs as Addressables GUIDs (Beetle Queen FireSpit projectilePrefab /
                # effectPrefab): resolve them to the asset as the object references were
                name_ = ror2_catalog.asset_name(val)
                if name_:
                    val = {"object": name_, "type": "GameObject", "guid": val}
            fields[f["fieldName"]] = val
        configs[t["targetType"].get("assemblyQualifiedName", "").split(",")[0]] = fields
    # projectile prefabs in the loaded bundles
    projectiles = {}
    for o in u.objects(env, "MonoBehaviour"):
        try:
            mb = o.read()
            name = u.script_name(mb)
        except Exception:
            continue
        if name not in ("ProjectileSimple", "ProjectileImpactExplosion", "ProjectileDamage", "ProjectileController",
                        "ProjectileDirectionalTargetFinder", "ProjectileSteerTowardTarget", "ProjectileCharacterController",
                        "ProjectileProximityBeamController", "ProjectileOverlapAttack", "ProjectileExplosion", "ProjectileDotZone",
                        "ProjectileSingleTargetImpact", "ProjectileTargetComponent", "ProjectileStickOnImpact", "ProjectileFuse",
                        "BoomerangProjectile", "ProjectileSphereTargetFinder"):
            continue
        go = mb.m_GameObject.read()
        root = go
        t = u.transform(go)
        while t.m_Father.m_PathID != 0:
            t = t.m_Father.read()
        root = t.m_GameObject.read()
        try:
            tt = o.read_typetree()
        except Exception:
            continue
        projectiles.setdefault(root.m_Name, {})[name] = {k: v for k, v in tt.items() if isinstance(v, (int, float, str, bool))}
        if "Rigidbody" not in projectiles[root.m_Name]:
            # Unity Rigidbody of the projectile root: gravity arcs (Beetle Queen spit, Clay Dunestrider tar) and drag
            try:
                rb = u.component(root, "Rigidbody")
                if rb is not None:
                    r_ = rb.read_typetree() if hasattr(rb, "read_typetree") else rb
                    projectiles[root.m_Name]["Rigidbody"] = {"useGravity": int(r_.get("m_UseGravity", 0)), "mass": float(r_.get("m_Mass", 1.0)),
                                                              "drag": float(r_.get("m_Drag", 0.0)), "isKinematic": int(r_.get("m_IsKinematic", 0))}
            except Exception:
                pass
        if "SphereCollider" not in projectiles[root.m_Name]:  # the projectile's own collider (impact radius)
            try:
                sc = u.component(root, "SphereCollider")
                if sc is not None:
                    c_ = sc.read_typetree() if hasattr(sc, "read_typetree") else sc
                    projectiles[root.m_Name]["SphereCollider"] = {"radius": float(c_.get("m_Radius", 0.0))}
            except Exception:
                pass
    footstep = mdl_scripts.get("FootstepHandler", {}).get("baseFootstepString")
    cd = body_scripts.get("CharacterDirection", {})
    stats["turnSpeed"] = cd.get("turnSpeed")
    death_behavior = body_scripts.get("CharacterDeathBehavior") or {}
    stats["death_state"] = (death_behavior.get("deathState") or {}).get("_typeName") or None  # effects of the death (configs)
    hurt = body_scripts.get("SetStateOnHurt")
    stats["hurt"] = {"threshold": hurt.get("hitThreshold", 0.15), "hitstun": bool(hurt.get("canBeHitStunned", 1))} if hurt else None
    return {"stats": stats, "capsule": capsule, "skills": skills, "ai": ai, "base_ai": base_ai, "configs": configs, "projectiles": projectiles,
            "footstep": footstep, **motion_components(body_scripts, mdl_scripts),
            "hitbox_groups": hitbox_groups, "dummy_names": dummy_names}


def _plain(v):
    """Typetree value -> JSON (object references keep only their path id)."""
    if isinstance(v, dict):
        if set(v) <= {"m_FileID", "m_PathID"}:
            return None
        return {k: _plain(x) for k, x in v.items()}
    if isinstance(v, list):
        return [_plain(x) for x in v]
    return v if isinstance(v, (int, float, str, bool)) or v is None else str(v)


def motion_components(body_scripts, mdl_scripts):
    """How RoR2 turns and aims the body (2026-11-19, "turning not real looking"):
    direction: CharacterDirection (turnSpeed: SmoothDampAngle time 360 / turnSpeed x 0.25; driveFromRootRotation +
    turnAnimatorParamsSets: Beetle Queen / Grandparent / Voidling turn by their TurnLeft / Right clips' root rotation).
    aim_animator: AimAnimator (aimType Smart: the legs face the travel, the AimYaw / AimPitch layers turn the upper body
    within yaw / pitch range; past range + giveup the whole body turns to the aim)."""
    cd = body_scripts.get("CharacterDirection") or {}
    aa = mdl_scripts.get("AimAnimator") or {}
    keep_cd = ("turnSpeed", "driveFromRootRotation", "shouldDirectPitch", "turnAnimatorParamsSets", "turnSoundName")
    keep_aa = ("aimType", "pitchRangeMin", "pitchRangeMax", "yawRangeMin", "yawRangeMax", "pitchGiveupRange", "yawGiveupRange",
               "giveupDuration", "raisedApproachSpeed", "loweredApproachSpeed", "smoothTime", "fullYaw", "enableAimWeight",
               "UseTransformedAimVector")
    return {"direction": {k: _plain(cd[k]) for k in keep_cd if k in cd} if cd else None,
            "aim_animator": {k: _plain(aa[k]) for k in keep_aa if k in aa} if aa else None}


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("keys", nargs="+")
    a = p.parse_args()
    for k in a.keys:
        extract(k)
