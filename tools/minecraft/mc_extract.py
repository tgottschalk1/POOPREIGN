"""Extract one Minecraft mob (data/minecraft_roster.json) into the source format the native builders consume.

    tools/.venv/Scripts/python.exe tools/minecraft/mc_extract.py <key>

Writes extracted/minecraft/<key>/ (never committed), the same files as tools/ror2/ror2_extract.py:
  model_src.json     the game's baked model (McLab model): part tree, initial poses, cube polygons
  skeleton.json      'Master' at the feet + one bone per ModelPart (Nightreign model space, facing -Z)
  model.json         every cube face as a quad skinned 100 % to its part's bone; one alpha-tested material
  textures/*.dds     the entity texture upscaled x16 nearest-neighbour (Nightreign's filtering keeps the pixels),
                     BC7 sRGB with alpha; flat normal map
  clips/<id>.json    Havok clips sampled from the model's own setupAnim (McLab anim) + manifest.json
  clips.json         per clip: name, duration, loop, travel speed (m/s) for root motion

Space conversion (MINECRAFT_IMPORT_PROGRESS.md): json = A * mc, A = [diag(1,-1,1)/16 | (0,1.5,0)]; a part matrix W
becomes A W A_lin^-1 (rotation conjugated by the y mirror, metres, unit-scale bones).
"""
import argparse
import io
import json
import math
from pathlib import Path
import subprocess
import sys
import zipfile

import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "ror2"))
from mc_env import ENV, OUT, ROOT  # noqa: E402
import mc_lab  # noqa: E402
import mc_items  # noqa: E402
import ror2_unity as u  # noqa: E402
from hk_spline_encode import encode_clip  # noqa: E402
from ror2_extract import write_dds, _dds  # noqa: E402

FPS = 30
TICK = 20.0                 # Minecraft ticks per second
UPSCALE = 16                # texture texels per Minecraft texel
FEET = 24.0                 # model pixel Y of the ground (LivingEntityRenderer translate 1.501 = 24/16)
A_LIN = np.diag([1 / 16, -1 / 16, 1 / 16])


def roster():
    return json.loads((ROOT / "data/minecraft_roster.json").read_text())["mobs"]


def a_affine():
    a = np.eye(4)
    a[:3, :3] = A_LIN
    a[1, 3] = FEET / 16
    return a


A = a_affine()
A_INV_LIN = np.eye(4)
A_INV_LIN[:3, :3] = np.linalg.inv(A_LIN)


def set_render_scale(scale):
    """The renderer's own scale inside LivingEntityRenderer (WitherBossRenderer.scale: 2.0) - applied inside the
    -1.501 feet translate, so the whole model-to-world conversion scales."""
    global A_LIN, A, A_INV_LIN
    A_LIN = np.diag([1 / 16, -1 / 16, 1 / 16]) * scale
    A = a_affine()
    A[1, 3] = FEET / 16 * scale
    A_INV_LIN = np.eye(4)
    A_INV_LIN[:3, :3] = np.linalg.inv(A_LIN)


def rot_zyx(x, y, z):
    """JOML rotationZYX(z, y, x) = Rz * Ry * Rx (ModelPart.translateAndRotate)."""
    cx, sx, cy, sy, cz, sz = math.cos(x), math.sin(x), math.cos(y), math.sin(y), math.cos(z), math.sin(z)
    rx = np.array([[1, 0, 0], [0, cx, -sx], [0, sx, cx]])
    ry = np.array([[cy, 0, sy], [0, 1, 0], [-sy, 0, cy]])
    rz = np.array([[cz, -sz, 0], [sz, cz, 0], [0, 0, 1]])
    return rz @ ry @ rx


def part_local(pose):
    """pose = [x, y, z, xRot, yRot, zRot, xs, ys, zs, visible] -> 4x4 in model pixels."""
    m = np.eye(4)
    s = np.array(pose[6:9], dtype=float)
    if len(pose) > 9 and not pose[9]:
        s = np.full(3, 1e-4)  # hidden part (ModelPart.visible = false)
    m[:3, :3] = rot_zyx(pose[3], pose[4], pose[5]) * s[None, :]
    m[:3, 3] = pose[0:3]
    return m


class Model:
    def __init__(self, src):
        self.parts = src["parts"]
        self.names = ["Master"]
        seen = {}
        for p in self.parts:
            n = p["name"]
            k = seen.get(n, 0)
            seen[n] = k + 1
            self.names.append(n if k == 0 else f"{n}_{k}")

    def rest_poses(self):
        """Bind pose: every part shown (a part the model hides at bake time still needs its geometry bound; clips
        hide it through its pose's visible flag)."""
        return [[*p["pos"], *p["rot"], *p["scale"], 1] for p in self.parts]

    def worlds(self, poses):
        """Model-pixel world matrices of every part for one set of poses (depth-first order, parents first)."""
        out = []
        for p, pose in zip(self.parts, poses):
            local = part_local(pose)
            out.append(out[p["parent"]] @ local if p["parent"] >= 0 else local)
        return out

    def json_worlds(self, poses, master=np.eye(4)):
        """Nightreign-space bone matrices: Master, then every part (A W A_lin^-1)."""
        return [master] + [master @ A @ w @ A_INV_LIN for w in self.worlds(poses)]

    def parent_bone(self, i):
        """Bone index of bone i's parent (Master for the model root)."""
        if i == 0:
            return -1
        p = self.parts[i - 1]["parent"]
        return 0 if p < 0 else p + 1

    def locals_(self, worlds):
        """Parent-relative (t, q, s) per bone. Havok composes scale down the hierarchy (child = parent * local), so the
        local is taken against the parent's full transform: a root scale (creeper swell) reaches every part once."""
        out = []
        for i, w in enumerate(worlds):
            parent = self.parent_bone(i)
            local = w if parent < 0 else np.linalg.inv(worlds[parent]) @ w
            t, _, s = u.decompose(local)
            r = local[:3, :3] / np.where(np.abs(s) < 1e-9, 1, s)[None, :]
            out.append((tuple(map(float, t)), tuple(map(float, u.mat_to_quat(r))), tuple(map(float, s))))
        return out


def _unit(m):
    n = m.copy()
    n[:3, :3] = m[:3, :3] / np.maximum(np.linalg.norm(m[:3, :3], axis=0), 1e-9)[None, :]
    return n


# Minecraft's OverlayTexture (LivingEntityRenderer): white for the creeper fuse flash (mix up to 0.75 white, 0.5625 at
# a typical progress), red for hurt / dying (mix 0.302 red). Nightreign cannot tint a mesh at runtime, so each part
# has a copy per layer on its own child bone; clips show a layer by scaling its bones to 1 (hidden: 1e-4).
OVERLAYS = (("w", (255, 255, 255), 0.5625), ("r", (255, 0, 0), 0.302))
# Per mob, LAYERS = the overlays plus its "skins" (roster: [{"tag", "texture"}]) - texture swaps the renderer makes
# (Vex charging) as full copies shown by the clips that need them (colour None: the skin's own texture).
LAYERS = OVERLAYS
HIDDEN = 1e-4
INFLATE = 0.004  # metres the overlay copies sit outside the base faces (no z-fighting)


def overlay_bone(model, layer, part):
    return 1 + len(model.parts) * (1 + layer) + part


class Attachment:
    """A held item variant (ItemInHandLayer): polygons in the holding part's pixel space, its own bone (child of the
    part) and material; clips show one variant at a time by scaling the bones (bow pulling stages)."""

    def __init__(self, model, index, part, item, hand):
        self.name = item
        self.part = model.names.index(part) - 1
        self.polys, self.texture, self.image = mc_items.item_polygons(item, hand)
        self.bone = 1 + len(model.parts) * (1 + len(LAYERS)) + index


def attachments(model, cfg):
    out = []
    for held in cfg.get("held", []):
        for item in held["variants"]:
            out.append(Attachment(model, len(out), held["part"], item, held.get("hand", "right")))
    return out


def skeleton_json(model, attached=()):
    locs = model.locals_(model.json_worlds(model.rest_poses()))
    bones = []
    for i, (t, q, s) in enumerate(locs):
        bones.append({"name": model.names[i], "path": model.names[i], "lock_translation": False, "parent": model.parent_bone(i),
                      "t": [*t, 0.0], "r": list(q), "s": [*s, 0.0]})
    for k, (tag, _, _) in enumerate(LAYERS):
        for i in range(len(model.parts)):
            name = f"{model.names[i + 1]}_{tag}"
            bones.append({"name": name, "path": name, "lock_translation": False, "parent": i + 1,
                          "t": [0.0, 0.0, 0.0, 0.0], "r": [0.0, 0.0, 0.0, 1.0], "s": [1.0, 1.0, 1.0, 0.0]})
    for a in attached:
        bones.append({"name": f"item_{a.name}", "path": f"item_{a.name}", "lock_translation": False, "parent": a.part + 1,
                      "t": [0.0, 0.0, 0.0, 0.0], "r": [0.0, 0.0, 0.0, 1.0], "s": [1.0, 1.0, 1.0, 0.0]})
    return {"bones": bones, "model_scale": 1.0, "source": f"Minecraft Java {ENV.version}"}


def mesh_json(model, layer=None, attachment=None, material=None, inflate=None):
    """One quad per cube face, posed by the rest pose (bind pose = rest pose), skinned to its part's bone (layer None)
    or to the part's overlay bone of that layer (pushed INFLATE along the face normal); with an attachment, that held
    item's polygons on its own bone."""
    worlds = model.json_worlds(model.rest_poses())
    pos, nrm, tan, uv, bi, bw, tris = [], [], [], [], [], [], []
    sources = []
    if attachment is not None:
        sources.append((attachment.part, attachment.bone, [{"polys": attachment.polys}]))
    else:
        for index, part in enumerate(model.parts):
            sources.append((index, index + 1 if layer is None else overlay_bone(model, layer, index), part["cubes"]))
    for index, bone, cubes in sources:
        bone_w = worlds[index + 1]  # json-space bone frame (A W A_lin^-1)
        for cube in cubes:
            for poly in cube["polys"]:
                vs = poly["v"]
                if len(vs) < 3:
                    continue
                pts = [bone_w @ np.array([*(A_LIN @ np.array(v[:3])), 1.0]) for v in vs]
                n = bone_w[:3, :3] @ (np.diag([1, -1, 1]) @ np.array(poly["n"]))
                n = n / max(np.linalg.norm(n), 1e-9)
                push = inflate if inflate is not None else INFLATE if layer is not None else 0.0
                if push:
                    pts = [np.array([*(p[:3] + n * push), 1.0]) for p in pts]
                p0, p1, p2 = (p[:3] for p in pts[:3])
                (u0, v0), (u1, v1), (u2, v2) = ((vs[k][3], vs[k][4]) for k in range(3))
                e1, e2, du1, dv1, du2, dv2 = p1 - p0, p2 - p0, u1 - u0, v1 - v0, u2 - u0, v2 - v0
                det = du1 * dv2 - du2 * dv1
                t = (e1 * dv2 - e2 * dv1) / det if abs(det) > 1e-12 else np.array([1.0, 0, 0])
                t = t - n * np.dot(n, t)
                t = t / max(np.linalg.norm(t), 1e-9)
                base = len(pos)
                for p, v in zip(pts, vs):
                    pos.append([round(float(c), 6) for c in p[:3]])
                    nrm.append([round(float(c), 5) for c in n])
                    tan.append([round(float(c), 5) for c in t] + [1.0])
                    uv.append([float(v[3]), float(v[4])])
                    bi.append([bone, 0, 0, 0])
                    bw.append([1.0, 0.0, 0.0, 0.0])
                tris.append([base, base + 1, base + 2])
                if len(vs) == 4:
                    tris.append([base, base + 2, base + 3])
    if material is None:
        material = 0 if layer is None else 1 + layer
    return {"material": material, "renderer": "eyes" if inflate is not None else "minecraft" if layer is None and attachment is None else
            (f"item_{attachment.name}" if attachment is not None else f"overlay_{LAYERS[layer][0]}"),
            "positions": pos, "normals": nrm, "tangents": tan, "uvs": uv, "bone_indices": bi, "bone_weights": bw, "triangles": tris}


def write_item_textures(attached, dst, out):
    names, infos = [], {}
    for a in attached:
        name = f"{dst}_item_{a.name}"
        img = a.image
        k = max(1, 512 // img.width)
        infos[name] = _bc7_srgb(img.resize((img.width * k, img.height * k), Image.NEAREST), out / "textures" / f"{name}.dds")
        names.append(name)
    return names, infos


def write_textures(cfg, dst, out):
    """Base texture plus the overlay mixes (white, red), each x16 nearest-neighbour, BC7 sRGB with alpha."""
    tex = out / "textures"
    tex.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(ENV.jar) as z:
        img = Image.open(io.BytesIO(z.read(cfg["texture"]))).convert("RGBA")
    img.save(out / "texture_src.png")
    stem = f"{dst}_{Path(cfg['texture']).stem}"
    names, infos = [stem], {}
    infos[stem] = _bc7_srgb(img.resize((img.width * UPSCALE, img.height * UPSCALE), Image.NEAREST), tex / f"{stem}.dds")
    arr = np.asarray(img).astype(np.float32)
    for tag, colour, weight in LAYERS:
        if colour is None:  # a skin: the renderer's other texture for this mob
            with zipfile.ZipFile(ENV.jar) as z:
                skin = Image.open(io.BytesIO(z.read(weight))).convert("RGBA")
            name = f"{stem}_{tag}"
            infos[name] = _bc7_srgb(skin.resize((skin.width * UPSCALE, skin.height * UPSCALE), Image.NEAREST), tex / f"{name}.dds")
            names.append(name)
            continue
        mixed = arr.copy()
        mixed[..., :3] = arr[..., :3] * (1 - weight) + np.array(colour, np.float32) * weight
        mimg = Image.fromarray(mixed.clip(0, 255).astype(np.uint8), "RGBA")
        name = f"{stem}_{tag}"
        infos[name] = _bc7_srgb(mimg.resize((img.width * UPSCALE, img.height * UPSCALE), Image.NEAREST), tex / f"{name}.dds")
        names.append(name)
    if cfg.get("eyes"):  # EyesLayer (RenderTypes.eyes): the eye texture drawn full-bright over the body
        with zipfile.ZipFile(ENV.jar) as z:
            eyes = Image.open(io.BytesIO(z.read(cfg["eyes"]))).convert("RGBA")
        name = f"{stem}_eyes"
        infos[name] = _bc7_srgb(eyes.resize((eyes.width * UPSCALE, eyes.height * UPSCALE), Image.NEAREST), tex / f"{name}.dds")
        names.append(name)
    flat = Image.new("RGBA", (64, 64), (128, 128, 255, 255))
    infos[f"{dst}_flat_n"] = write_dds(flat, tex / f"{dst}_flat_n.dds", "n")
    return names, infos


def _bc7_srgb(img, path):
    """BC7_UNORM_SRGB (DXGI 99, TPF 102 as NrTool's native texture packer) with the texture's alpha, nearest mips:
    Minecraft textures are cut out by alpha (hat layers, eyes); BC1 would drop it."""
    import etcpak
    w, h = img.size
    levels, data, cur = 0, b"", img
    while True:
        cw, ch = cur.size
        data += etcpak.compress_bc7(cur.tobytes("raw", "RGBA"), cw, ch, None)
        levels += 1
        if cw <= 4 or ch <= 4:
            break
        cur = cur.resize((max(4, cw // 2), max(4, ch // 2)), Image.BOX)
    path.write_bytes(_dds(w, h, levels, 99, 16) + data)
    return {"width": w, "height": h, "mips": levels, "format": "BC7_UNORM_SRGB", "tpf_format": 102}


# ----------------------------------------------------------------------------------------------- clips
# A clip: id, name, loop, travel (m/s root motion), frames (render-state fields per 30 fps frame), optional
# master(i, n) -> 4x4 Nightreign-space root transform, overlay {"w"|"r": (i, n) -> bool}, hurt_variant.
def ticks_frames(ticks, fields):
    n = max(2, int(round(ticks / TICK * FPS)) + 1)
    return [fields(i * ticks / (n - 1)) for i in range(n)]


def walk_cycle(v):
    """WalkAnimationState: speed -> min(4 v, 1) for v blocks/tick; position advances by speed per tick; one leg
    cycle = 2 pi / 0.6662 of position."""
    s = min(4 * v, 1.0)
    return s, (2 * math.pi / 0.6662) / s


def death_roll(i, n, flip=90.0):
    """LivingEntityRenderer.setupRotations: f = sqrt((deathTime - 1) / 20 * 1.6) <= 1, roll f * getFlipDegrees (90;
    spiders 180) over 20 ticks."""
    ticks = 20.0 * i / max(1, n - 1)
    f = min(1.0, math.sqrt(max(0.0, ticks / 20 * 1.6)))
    angle = math.radians(flip * f)
    m = np.eye(4)
    m[:3, :3] = np.array([[math.cos(angle), -math.sin(angle), 0], [math.sin(angle), math.cos(angle), 0], [0, 0, 1]])
    return m


def red(i, n):
    return True


def humanoid_clips(cfg):
    """HumanoidModel mobs (zombie). Times in ticks; travel speeds in blocks per tick (measured in the reference lab)."""
    wander = cfg.get("wander_speed_bt", 0.06)
    chase = cfg.get("chase_speed_bt", 0.0844)
    swing = cfg.get("swing_ticks", 6)

    def state(t, pos=0.0, speed=0.0, aggressive=False, swing_at=None):
        return {"ageInTicks": t, "walkAnimationPos": pos, "walkAnimationSpeed": speed, "isAggressive": aggressive,
                "swingAnimation": min(t / swing, 1.0) if swing_at is not None and t < swing else 0.0}

    clips = []
    idle_ticks = 280  # head/arm bob periods 2 pi/0.09 and 2 pi/0.067 ticks: 280 ~ 4 and 3 cycles
    for cid, aggressive, name in ((3000, False, "Idle"), (3001, True, "IdleAggressive")):
        clips.append({"id": cid, "name": name, "loop": True, "travel": 0.0, "hurt_variant": True,
                      "frames": ticks_frames(idle_ticks, lambda t, a=aggressive: state(t, aggressive=a))})
    for cid, v, aggressive, name in ((3002, wander, False, "Walk"), (3003, chase, True, "Chase")):
        s, cycle = walk_cycle(v)
        clips.append({"id": cid, "name": name, "loop": True, "travel": v * TICK, "hurt_variant": True,
                      "frames": ticks_frames(cycle, lambda t, s=s, a=aggressive: state(t, s * t, s, a))})
    clips.append({"id": 3004, "name": "Attack", "loop": False, "travel": 0.0,
                  "frames": ticks_frames(10, lambda t: state(t, aggressive=True, swing_at=0))})
    s, _ = walk_cycle(chase)
    clips.append({"id": 3005, "name": "AttackMoving", "loop": False, "travel": chase * TICK,
                  "frames": ticks_frames(10, lambda t: state(t, s * t, s, True, swing_at=0))})
    clips.append({"id": 3006, "name": "Death", "loop": False, "travel": 0.0, "master": death_roll, "overlay": {"r": red},
                  "frames": ticks_frames(20, lambda t: state(t))})
    clips.append({"id": 3007, "name": "Hurt", "loop": False, "travel": 0.0, "overlay": {"r": red},
                  "frames": ticks_frames(10, lambda t: state(t, aggressive=True))})
    return clips


def creeper_scale(level):
    """CreeperRenderer.scale at swell `level` ticks (swelling = level / (maxSwell - 2)) -> (xz, y), and whether the
    white overlay is on (getWhiteOverlayProgress: (int)(f * 10) % 2 != 0)."""
    raw = level / 28.0
    wobble = 1 + math.sin(raw * 100) * raw * 0.01
    f = min(max(raw, 0.0), 1.0) ** 4
    return (1 + f * 0.4) * wobble, (1 + f * 0.1) / wobble, raw > 0 and int(raw * 10) % 2 != 0


def creeper_clips(cfg):
    """Creeper: walk cycles, swell / deflate in 5-tick steps (the controller tracks Creeper.swell exactly and picks
    the clip starting at its level), the four explosion tiers, death and hurt."""
    wander = cfg.get("wander_speed_bt", 0.0863)
    chase = cfg.get("chase_speed_bt", 0.1349)

    def state(t, pos=0.0, speed=0.0, swell=0.0):
        return {"ageInTicks": t, "walkAnimationPos": pos, "walkAnimationSpeed": speed, "swelling": swell}

    def swell_master(levels):
        def f(i, n):
            xz, y, _ = creeper_scale(levels(i, n))
            return np.diag([xz, y, xz, 1.0])
        return f

    def swell_white(levels):
        return lambda i, n: creeper_scale(levels(i, n))[2]

    clips = [{"id": 3000, "name": "Idle", "loop": True, "travel": 0.0, "hurt_variant": True, "frames": ticks_frames(40, lambda t: state(t))}]
    for cid, v, name in ((3002, wander, "Walk"), (3003, chase, "Chase")):
        s, cycle = walk_cycle(v)
        clips.append({"id": cid, "name": name, "loop": True, "travel": v * TICK, "hurt_variant": True,
                      "frames": ticks_frames(cycle, lambda t, s=s: state(t, s * t, s))})
    for k in range(0, 30, 5):  # swell from level k to 30
        lv = lambda i, n, k=k: k + (30 - k) * i / max(1, n - 1)
        clips.append({"id": 3010 + k // 5, "name": f"Swell{k}", "loop": False, "travel": 0.0, "master": swell_master(lv),
                      "overlay": {"w": swell_white(lv)}, "frames": ticks_frames(30 - k, lambda t, k=k: state(t, swell=(k + t) / 28))})
    for k in range(5, 35, 5):  # deflate from level k to 0
        lv = lambda i, n, k=k: k * (1 - i / max(1, n - 1))
        clips.append({"id": 3020 + k // 5, "name": f"Deflate{k}", "loop": False, "travel": 0.0, "master": swell_master(lv),
                      "overlay": {"w": swell_white(lv)}, "frames": ticks_frames(k, lambda t, k=k: state(t, swell=(k - t) / 28))})
    full = lambda i, n: 30
    for tier in range(4):  # held at full swell while the native blast of that distance tier fires
        clips.append({"id": 3030 + tier, "name": f"Explode{tier}", "loop": False, "travel": 0.0, "master": swell_master(full),
                      "overlay": {"w": swell_white(full)}, "frames": ticks_frames(4, lambda t: state(t, swell=30 / 28))})
    clips.append({"id": 3006, "name": "Death", "loop": False, "travel": 0.0, "master": death_roll, "overlay": {"r": red},
                  "frames": ticks_frames(20, lambda t: state(t))})
    clips.append({"id": 3007, "name": "Hurt", "loop": False, "travel": 0.0, "overlay": {"r": red}, "frames": ticks_frames(10, lambda t: state(t))})
    return clips


# RangedBowAttackGoal strafing: MoveControl.strafe(+-0.5, +-0.5) = 45 deg diagonals (Nightreign model space: forward
# -Z, right -X); measured 1.95 b/s in the reference lab.
STRAFES = (("FR", (-1, -1)), ("FL", (1, -1)), ("BR", (-1, 1)), ("BL", (1, 1)))


def bow_pull(ticks):
    """items/bow.json while using: use_duration / 20 -> bow_pulling_0 (< 0.65), _1 (< 0.9), _2."""
    pull = ticks / 20.0
    return "bow_pulling_0" if pull < 0.65 else "bow_pulling_1" if pull < 0.9 else "bow_pulling_2"


def skeleton_clips(cfg):
    """Skeleton (AbstractSkeleton + RangedBowAttackGoal): bow held (ITEM pose) while passive, aimed (BOW_AND_ARROW)
    while aggressive; approach / strafe / stand, each also as a 20-tick draw with the bow's pulling stages."""
    wander = cfg.get("wander_speed_bt", 0.1376)
    chase = cfg.get("chase_speed_bt", 0.1376)
    strafe = cfg.get("strafe_speed_bt", 0.0973)

    def state(t, pos=0.0, speed=0.0, aim=False):
        return {"ageInTicks": t, "walkAnimationPos": pos, "walkAnimationSpeed": speed, "isAggressive": aim, "isHoldingBow": True,
                "mainArm": "RIGHT", "rightArmPose": "BOW_AND_ARROW" if aim else "ITEM", "leftArmPose": "EMPTY"}

    clips = [{"id": 3000, "name": "Idle", "loop": True, "travel": 0.0, "hurt_variant": True, "frames": ticks_frames(280, lambda t: state(t))},
             {"id": 3001, "name": "IdleAim", "loop": True, "travel": 0.0, "hurt_variant": True, "frames": ticks_frames(280, lambda t: state(t, aim=True))}]
    s, cycle = walk_cycle(wander)
    clips.append({"id": 3002, "name": "Walk", "loop": True, "travel": wander * TICK, "hurt_variant": True,
                  "frames": ticks_frames(cycle, lambda t, s=s: state(t, s * t, s))})
    s, cycle = walk_cycle(chase)
    clips.append({"id": 3003, "name": "ChaseAim", "loop": True, "travel": chase * TICK, "hurt_variant": True,
                  "frames": ticks_frames(cycle, lambda t, s=s: state(t, s * t, s, True))})
    ss, scycle = walk_cycle(strafe)
    for k, (tag, d) in enumerate(STRAFES):
        clips.append({"id": 3050 + k, "name": f"Strafe{tag}", "loop": True, "travel": strafe * TICK, "travel_dir": [d[0] / 2 ** .5, d[1] / 2 ** .5],
                      "hurt_variant": True, "frames": ticks_frames(scycle, lambda t, s=ss: state(t, s * t, s, True))})
    draws = [("Draw", 0.0, 0.0, None, None), ("DrawChase", chase, s, None, None)]
    draws += [(f"DrawStrafe{tag}", strafe, ss, [d[0] / 2 ** .5, d[1] / 2 ** .5], None) for tag, d in STRAFES]
    for k, (name, v, sp, direction, _) in enumerate(draws):
        clip = {"id": 3060 + k, "name": name, "loop": False, "travel": v * TICK, "item": lambda i, n: bow_pull(20.0 * i / max(1, n - 1)),
                "frames": ticks_frames(20, lambda t, sp=sp: state(t, sp * t, sp, True))}
        if direction:
            clip["travel_dir"] = direction
        clips.append(clip)
    # release (performRangedAttack): the bow back at rest; the controller plays it at the shot, its TAE fires the arrow
    shoots = [("Shoot", 0.0, 0.0, None), ("ShootChase", chase, s, None)]
    shoots += [(f"ShootStrafe{tag}", strafe, ss, [d[0] / 2 ** .5, d[1] / 2 ** .5]) for tag, d in STRAFES]
    for k, (name, v, sp, direction) in enumerate(shoots):
        clip = {"id": 3070 + k, "name": name, "loop": False, "travel": v * TICK, "frames": ticks_frames(5, lambda t, sp=sp: state(t, sp * t, sp, True))}
        if direction:
            clip["travel_dir"] = direction
        clips.append(clip)
    clips.append({"id": 3006, "name": "Death", "loop": False, "travel": 0.0, "master": death_roll, "overlay": {"r": red},
                  "frames": ticks_frames(20, lambda t: state(t))})
    clips.append({"id": 3007, "name": "Hurt", "loop": False, "travel": 0.0, "overlay": {"r": red}, "frames": ticks_frames(10, lambda t: state(t, aim=True))})
    return clips


def leap_arc(vh, vy):
    """LivingEntity.travel airborne after LeapAtTargetGoal / a jump: each tick move, then vy = (vy - 0.08) * 0.98 and
    the horizontal speed x 0.91 (air friction) until it lands -> per-tick (horizontal distance, height)."""
    x = y = 0.0
    out = [(0.0, 0.0)]
    while True:
        x, y = x + vh, y + vy
        vy, vh = (vy - 0.08) * 0.98, vh * 0.91
        if y <= 0:
            out.append((x, 0.0))
            return out
        out.append((x, y))


def lift(arc):
    """Master transform raising the body along a jump arc (the capsule stays on the ground; root motion carries it)."""
    def f(i, n):
        t = (len(arc) - 1) * i / max(1, n - 1)
        k = min(int(t), len(arc) - 2)
        y = arc[k][1] + (arc[k + 1][1] - arc[k][1]) * (t - k)
        m = np.eye(4)
        m[1, 3] = y
        return m
    return f


def spider_clips(cfg):
    """Spider (SpiderModel, LivingEntityRenderState): legs from the walk animation only (no attack pose), the leap of
    LeapAtTargetGoal(0.4), the 180 deg death flip (SpiderRenderer.getFlipDegrees)."""
    wander = cfg.get("wander_speed_bt", 0.1)
    chase = cfg.get("chase_speed_bt", 0.1252)

    def state(t, pos=0.0, speed=0.0):
        return {"ageInTicks": t, "walkAnimationPos": pos, "walkAnimationSpeed": speed}

    clips = [{"id": 3000, "name": "Idle", "loop": True, "travel": 0.0, "hurt_variant": True, "frames": ticks_frames(40, lambda t: state(t))}]
    for cid, v, name in ((3002, wander, "Walk"), (3003, chase, "Chase")):
        sp, cycle = walk_cycle(v)
        clips.append({"id": cid, "name": name, "loop": True, "travel": v * TICK, "hurt_variant": True,
                      "frames": ticks_frames(cycle, lambda t, sp=sp: state(t, sp * t, sp))})
    sp, _ = walk_cycle(chase)
    swing = cfg.get("swing_ticks", 8)
    clips.append({"id": 3004, "name": "Attack", "loop": False, "travel": 0.0, "frames": ticks_frames(swing, lambda t: state(t))})
    clips.append({"id": 3005, "name": "AttackMoving", "loop": False, "travel": chase * TICK,
                  "frames": ticks_frames(swing, lambda t: state(t, sp * t, sp))})
    arc = leap_arc(0.4 + 0.2 * chase, 0.4)  # LeapAtTargetGoal.start: toward the target x 0.4 + delta x 0.2, yd 0.4
    ticks = len(arc) - 1
    clips.append({"id": 3008, "name": "Leap", "loop": False, "travel": arc[-1][0] / ticks * TICK, "master": lift(arc),
                  "frames": ticks_frames(ticks, lambda t: state(t, sp * t, sp))})
    flip = cfg.get("death_flip", 90.0)
    clips.append({"id": 3006, "name": "Death", "loop": False, "travel": 0.0, "master": lambda i, n: death_roll(i, n, flip),
                  "overlay": {"r": red}, "frames": ticks_frames(20, lambda t: state(t))})
    clips.append({"id": 3007, "name": "Hurt", "loop": False, "travel": 0.0, "overlay": {"r": red}, "frames": ticks_frames(10, lambda t: state(t))})
    return clips


def enderman_clips(cfg):
    """Enderman (EndermanModel, EndermanRenderState): calm / creepy (angry: mouth open, head raised) idle and travel,
    the arm swing (8 ticks measured) standing and moving; the teleport has no pose (the body jumps)."""
    wander = cfg.get("wander_speed_bt", 0.1984)
    chase = cfg.get("chase_speed_bt", 0.446)
    swing = cfg.get("swing_ticks", 8)

    def state(t, pos=0.0, speed=0.0, creepy=False, swing_at=None):
        return {"ageInTicks": t, "walkAnimationPos": pos, "walkAnimationSpeed": speed, "isCreepy": creepy, "mainArm": "RIGHT",
                "swingAnimation": min(t / swing, 1.0) if swing_at is not None and t < swing else 0.0}

    clips = []
    for cid, creepy, name in ((3000, False, "Idle"), (3001, True, "IdleCreepy")):
        clips.append({"id": cid, "name": name, "loop": True, "travel": 0.0, "hurt_variant": True,
                      "frames": ticks_frames(80, lambda t, c=creepy: state(t, creepy=c))})
    for cid, v, creepy, name in ((3002, wander, False, "Walk"), (3003, chase, True, "Chase")):
        sp, cycle = walk_cycle(v)
        clips.append({"id": cid, "name": name, "loop": True, "travel": v * TICK, "hurt_variant": True,
                      "frames": ticks_frames(cycle, lambda t, sp=sp, c=creepy: state(t, sp * t, sp, c))})
    sp, _ = walk_cycle(chase)
    clips.append({"id": 3004, "name": "Attack", "loop": False, "travel": 0.0,
                  "frames": ticks_frames(swing, lambda t: state(t, creepy=True, swing_at=0))})
    clips.append({"id": 3005, "name": "AttackMoving", "loop": False, "travel": chase * TICK,
                  "frames": ticks_frames(swing, lambda t: state(t, sp * t, sp, True, swing_at=0))})
    clips.append({"id": 3006, "name": "Death", "loop": False, "travel": 0.0, "master": death_roll, "overlay": {"r": red},
                  "frames": ticks_frames(20, lambda t: state(t, creepy=True))})
    clips.append({"id": 3007, "name": "Hurt", "loop": False, "travel": 0.0, "overlay": {"r": red},
                  "frames": ticks_frames(10, lambda t: state(t, creepy=True))})
    return clips


def crossbow_pull(ticks, charge):
    """items/crossbow.json while charging: crossbow/pull = ticks / charge duration -> pulling_0 (< 0.58), _1 (< 1.0), _2."""
    pull = ticks / charge
    return "crossbow_pulling_0" if pull < 0.58 else "crossbow_pulling_1" if pull < 1.0 else "crossbow_pulling_2"


def illager_clips(cfg):
    """IllagerModel mobs (IllagerRenderState.armPose, AbstractIllager.getArmPose per class):
    vindicator  CROSSED while calm; ATTACKING (axe raised, swingWeaponDown) while aggressive - the axe only shows then
                (VindicatorRenderer's item layer);
    pillager    CROSSBOW_HOLD (crossbow always held), CROSSBOW_CHARGE for the 25-tick charge with the pull stages, the
                loaded crossbow ("crossbow_arrow") while it waits to shoot;
    evoker      CROSSED, SPELLCASTING while a spell is cast (arms raised and waving)."""
    kind = cfg["illager"]
    wander = cfg.get("wander_speed_bt", 0.0972)
    chase = cfg.get("chase_speed_bt", 0.27)
    swing = cfg.get("swing_ticks", 8)
    charge = cfg.get("charge_ticks", 25)

    def state(t, pos=0.0, speed=0.0, pose="CROSSED", aggressive=False, swing_at=None, using=0.0, holding=False):
        return {"ageInTicks": t, "walkAnimationPos": pos, "walkAnimationSpeed": speed, "armPose": pose, "isAggressive": aggressive,
                "mainArm": "RIGHT", "holdingItem": holding, "maxCrossbowChargeDuration": charge, "ticksUsingItem": using,
                "swingAnimation": min(t / swing, 1.0) if swing_at is not None and t < swing else 0.0}

    def travel(cid, name, v, item=None, **kw):
        sp, cycle = walk_cycle(v)
        clip = {"id": cid, "name": name, "loop": True, "travel": v * TICK, "hurt_variant": True,
                "frames": ticks_frames(cycle, lambda t: state(t, sp * t, sp, **kw))}
        if item is not None:
            clip["item"] = item
        return clip

    def idle(cid, name, item=None, ticks=80, **kw):
        clip = {"id": cid, "name": name, "loop": True, "travel": 0.0, "hurt_variant": True, "frames": ticks_frames(ticks, lambda t: state(t, **kw))}
        if item is not None:
            clip["item"] = item
        return clip

    none = lambda i, n: None  # noqa: E731
    clips = []
    if kind == "vindicator":
        axe = lambda i, n: "iron_axe"  # noqa: E731
        clips += [idle(3000, "Idle", none), idle(3001, "IdleAggressive", axe, pose="ATTACKING", aggressive=True, holding=True),
                  travel(3002, "Walk", wander, none), travel(3003, "Chase", chase, axe, pose="ATTACKING", aggressive=True, holding=True)]
        sp, _ = walk_cycle(chase)
        clips.append({"id": 3004, "name": "Attack", "loop": False, "travel": 0.0, "item": axe,
                      "frames": ticks_frames(swing, lambda t: state(t, pose="ATTACKING", aggressive=True, swing_at=0, holding=True))})
        clips.append({"id": 3005, "name": "AttackMoving", "loop": False, "travel": chase * TICK, "item": axe,
                      "frames": ticks_frames(swing, lambda t: state(t, sp * t, sp, "ATTACKING", True, 0, holding=True))})
        dying, hurt = dict(pose="ATTACKING", aggressive=True, holding=True), axe
    elif kind == "pillager":
        bow = lambda i, n: "crossbow"  # noqa: E731
        loaded = lambda i, n: "crossbow_arrow"  # noqa: E731
        hold = dict(pose="CROSSBOW_HOLD", holding=True)
        clips += [idle(3000, "Idle", bow, **hold), idle(3001, "IdleLoaded", loaded, **hold),
                  travel(3002, "Walk", wander, bow, **hold), travel(3003, "Chase", chase, bow, **hold),
                  travel(3009, "ChaseLoaded", cfg.get("loaded_speed_bt", 0.0675), loaded, **hold)]  # canRun false: half speed
        clips.append({"id": 3004, "name": "Charge", "loop": False, "travel": 0.0,
                      "item": lambda i, n: crossbow_pull(charge * i / max(1, n - 1), charge),
                      "frames": ticks_frames(charge, lambda t: state(t, pose="CROSSBOW_CHARGE", using=t, holding=True))})
        dying, hurt = hold, bow
    else:  # evoker
        sp, cycle = walk_cycle(chase)
        clips += [idle(3000, "Idle", none), travel(3002, "Walk", wander, none), travel(3003, "Flee", chase, none),
                  idle(3004, "Cast", none, ticks=40, pose="SPELLCASTING")]
        dying, hurt = {}, none
    clips.append({"id": 3006, "name": "Death", "loop": False, "travel": 0.0, "master": death_roll, "overlay": {"r": red}, "item": hurt,
                  "frames": ticks_frames(20, lambda t: state(t, **dying))})
    clips.append({"id": 3007, "name": "Hurt", "loop": False, "travel": 0.0, "overlay": {"r": red}, "item": hurt,
                  "frames": ticks_frames(10, lambda t: state(t, **dying))})
    return clips


def hover(height):
    m = np.eye(4)
    m[1, 3] = height
    return lambda i, n: m


def vex_clips(cfg):
    """Vex (VexModel, VexRenderState): wings beating with ageInTicks, the sword arm raised while charging (and the
    vex_charging skin, VexRenderer); held `hover_m` above the ground (it flies through blocks in Minecraft)."""
    wander = cfg.get("wander_speed_bt", 0.139)
    chase = cfg.get("chase_speed_bt", 0.556)
    lift = hover(cfg.get("hover_m", 1.0))
    charging_skin = {"c": lambda i, n: True}

    def state(t, charging=False):
        return {"ageInTicks": t, "walkAnimationPos": 0.0, "walkAnimationSpeed": 0.0, "isCharging": charging, "mainArm": "RIGHT",
                "holdingItem": True}

    clips = [{"id": 3000, "name": "Idle", "loop": True, "travel": 0.0, "hurt_variant": True, "master": lift, "frames": ticks_frames(40, lambda t: state(t))},
             {"id": 3002, "name": "Walk", "loop": True, "travel": wander * TICK, "hurt_variant": True, "master": lift, "frames": ticks_frames(40, lambda t: state(t))},
             {"id": 3003, "name": "Charge", "loop": True, "travel": chase * TICK, "hurt_variant": True, "master": lift, "overlay": charging_skin,
              "frames": ticks_frames(20, lambda t: state(t, True))},
             {"id": 3004, "name": "Strike", "loop": False, "travel": 0.0, "master": lift, "overlay": charging_skin, "frames": ticks_frames(6, lambda t: state(t, True))}]
    fall = lambda i, n: hover(cfg.get("hover_m", 1.0) * (1 - i / max(1, n - 1)))(i, n) @ death_roll(i, n)  # noqa: E731
    clips.append({"id": 3006, "name": "Death", "loop": False, "travel": 0.0, "master": fall, "overlay": {"r": red}, "frames": ticks_frames(20, lambda t: state(t))})
    clips.append({"id": 3007, "name": "Hurt", "loop": False, "travel": 0.0, "master": lift, "overlay": {"r": red}, "frames": ticks_frames(10, lambda t: state(t))})
    return clips


def attack_ticks_clips(cfg, extra=None):
    """Mobs whose model swings from attackTicksRemaining (Iron Golem, Ravager: doHurtTarget sets it to 10, the client
    counts it down): idle, stroll / chase travel, the 10-tick attack standing and moving, death, hurt."""
    wander = cfg["wander_speed_bt"]
    chase = cfg["chase_speed_bt"]
    ticks = cfg.get("attack_anim_ticks", 10)

    def state(t, pos=0.0, speed=0.0, attack=0.0):
        return {"ageInTicks": t, "walkAnimationPos": pos, "walkAnimationSpeed": speed, "attackTicksRemaining": attack, **(extra or {})}

    clips = [{"id": 3000, "name": "Idle", "loop": True, "travel": 0.0, "hurt_variant": True, "frames": ticks_frames(80, lambda t: state(t))}]
    for cid, v, name in ((3002, wander, "Walk"), (3003, chase, "Chase")):
        sp, cycle = walk_cycle(v)
        clips.append({"id": cid, "name": name, "loop": True, "travel": v * TICK, "hurt_variant": True,
                      "frames": ticks_frames(cycle, lambda t, sp=sp: state(t, sp * t, sp))})
    sp, _ = walk_cycle(chase)
    clips.append({"id": 3004, "name": "Attack", "loop": False, "travel": 0.0,
                  "frames": ticks_frames(ticks, lambda t: state(t, attack=max(0.0, ticks - t)))})
    clips.append({"id": 3005, "name": "AttackMoving", "loop": False, "travel": chase * TICK,
                  "frames": ticks_frames(ticks, lambda t: state(t, sp * t, sp, max(0.0, ticks - t)))})
    clips.append({"id": 3006, "name": "Death", "loop": False, "travel": 0.0, "master": death_roll, "overlay": {"r": red},
                  "frames": ticks_frames(20, lambda t: state(t))})
    clips.append({"id": 3007, "name": "Hurt", "loop": False, "travel": 0.0, "overlay": {"r": red}, "frames": ticks_frames(10, lambda t: state(t))})
    return clips


def with_health_variants(clips, cfg):
    """Health-dependent skins (Iron Golem crackiness: low < 75 %, medium < 50 %, high < 25 % health): a copy of every
    clip per level with that level's crack skin shown over the body ("<name>Crack1" .. "Crack3"); the controller picks
    the copy for the current health."""
    levels = cfg.get("health_skins", [])
    if not levels:
        return clips
    out = list(clips)
    next_id = 3100
    for k, level in enumerate(levels, 1):
        for c in clips:
            overlay = dict(c.get("overlay", {}))
            overlay[level["tag"]] = lambda i, n: True
            out.append({**c, "id": next_id, "name": f"{c['name']}Crack{k}", "overlay": overlay})
            next_id += 1
    return out


def wither_clips(cfg):
    """Wither (WitherBossModel x2, WitherBossRenderer): the 220-tick invulnerable spawn on the ground (scale 1.5 -> 2,
    the blue invulnerable texture while invulnerableTicks > 80 or (ticks / 5) % 2 != 1), the explosion tiers, the rise
    to `hover_high` (5 blocks above its target while not powered), hover / fly there, the descent to `hover_low` when
    powered (at half health: the wither_armor layer from then on), death where it hangs."""
    high, low = cfg.get("hover_high", 5.0), cfg.get("hover_low", 1.5)
    fly = cfg.get("chase_speed_bt", 0.36)
    inv_ticks = 220

    def state(t, inv=0.0, powered=False):
        return {"ageInTicks": t, "walkAnimationPos": 0.0, "walkAnimationSpeed": 0.0, "invulnerableTicks": inv, "isPowered": powered}

    def at(height, scale=1.0):
        m = np.diag([scale, scale, scale, 1.0])
        m[1, 3] = height
        return m

    def spawn_master(i, n):
        left = inv_ticks * (1 - i / max(1, n - 1))
        return at(0.0, (2.0 - left / inv_ticks * 0.5) / 2.0)

    def spawn_skin(i, n):
        left = int(inv_ticks * (1 - i / max(1, n - 1)))
        return left > 0 and (left > 80 or (left // 5) % 2 != 1)

    armour = {"a": lambda i, n: True}
    clips = [{"id": 3000, "name": "Spawn", "loop": False, "travel": 0.0, "master": spawn_master, "overlay": {"i": spawn_skin},
              "frames": ticks_frames(inv_ticks, lambda t: state(t, inv_ticks - t))}]
    for tier in range(5):  # the blast of WitherBoss.customServerAiStep (power 7) - the controller picks the tier
        clips.append({"id": 3010 + tier, "name": f"Explode{tier}", "loop": False, "travel": 0.0, "master": lambda i, n: at(0.0),
                      "frames": ticks_frames(4, lambda t: state(t))})
    clips.append({"id": 3001, "name": "Rise", "loop": False, "travel": 0.0, "master": lambda i, n: at(high * i / max(1, n - 1)),
                  "frames": ticks_frames(20, lambda t: state(t))})
    for cid, name, h, v, ov, pw in ((3002, "Hover", high, 0.0, {}, False), (3003, "Fly", high, fly, {}, False),
                                    (3004, "HoverLow", low, 0.0, armour, True), (3005, "FlyLow", low, fly, armour, True)):
        clips.append({"id": cid, "name": name, "loop": True, "travel": v * TICK, "hurt_variant": True, "master": lambda i, n, h=h: at(h),
                      "overlay": dict(ov), "frames": ticks_frames(40, lambda t, pw=pw: state(t, powered=pw))})
    clips.append({"id": 3008, "name": "Descend", "loop": False, "travel": 0.0, "overlay": dict(armour),
                  "master": lambda i, n: at(high + (low - high) * i / max(1, n - 1)), "frames": ticks_frames(40, lambda t: state(t, powered=True))})
    for cid, name, h, ov in ((3006, "Death", high, {}), (3009, "DeathLow", low, armour)):
        clips.append({"id": cid, "name": name, "loop": False, "travel": 0.0, "master": lambda i, n, h=h: at(h) @ death_roll(i, n),
                      "overlay": {**ov, "r": red}, "frames": ticks_frames(20, lambda t: state(t))})
    clips.append({"id": 3007, "name": "Hurt", "loop": False, "travel": 0.0, "master": lambda i, n: at(high), "overlay": {"r": red},
                  "frames": ticks_frames(10, lambda t: state(t))})
    return clips


def dragon_clips(cfg):
    """Ender Dragon (EnderDragonModel, EnderDragonRenderState): wings from flapTime (in flight += 0.2 / (10 x horizontal
    speed + 1) a tick - one beat a second at its speed; sitting += 0.1), neck / tail at rest (the flight history the
    renderer bends them with is not reproduced). Heights: holding pattern `fly_high`, strafe / charge `fly_low`, perched
    on the ground; climb / dive / land / take off between them; the death rise (200 ticks, 0.1 b/t up)."""
    high, low = cfg.get("fly_high", 14.0), cfg.get("fly_low", 5.0)
    speed = cfg.get("chase_speed_bt", 0.45)
    flap = 0.2 / (10 * speed + 1)

    def state(t, rate=flap, sitting=False, landing=False, death=0.0):
        return {"ageInTicks": t, "flapTime": t * rate, "isSitting": sitting, "isLandingOrTakingOff": landing, "deathTime": death,
                "partialTicks": 0.0}

    def at(h):
        m = np.eye(4)
        m[1, 3] = h
        return m

    def ramp(a, b):
        return lambda i, n: at(a + (b - a) * i / max(1, n - 1))

    beat = int(round(1 / flap))
    clips = [{"id": 3000, "name": "FlyHigh", "loop": True, "travel": speed * TICK, "hurt_variant": True, "master": lambda i, n: at(high),
              "frames": ticks_frames(beat, lambda t: state(t))},
             {"id": 3001, "name": "FlyLow", "loop": True, "travel": speed * TICK, "hurt_variant": True, "master": lambda i, n: at(low),
              "frames": ticks_frames(beat, lambda t: state(t))},
             {"id": 3002, "name": "Dive", "loop": False, "travel": speed * TICK, "master": ramp(high, low), "frames": ticks_frames(30, lambda t: state(t))},
             {"id": 3003, "name": "Climb", "loop": False, "travel": speed * TICK, "master": ramp(low, high), "frames": ticks_frames(30, lambda t: state(t))},
             {"id": 3004, "name": "Land", "loop": False, "travel": 0.0, "master": ramp(low, 0.0),
              "frames": ticks_frames(40, lambda t: state(t, landing=True))},
             {"id": 3005, "name": "Perch", "loop": True, "travel": 0.0, "hurt_variant": True, "master": lambda i, n: at(0.0),
              "frames": ticks_frames(20, lambda t: state(t, 0.1, sitting=True))},
             {"id": 3008, "name": "Roar", "loop": False, "travel": 0.0, "master": lambda i, n: at(0.0),
              "frames": ticks_frames(40, lambda t: state(t, 0.1, sitting=True))},
             {"id": 3009, "name": "Takeoff", "loop": False, "travel": speed * TICK * 0.5, "master": ramp(0.0, high),
              "frames": ticks_frames(60, lambda t: state(t, landing=True))},
             {"id": 3006, "name": "Death", "loop": False, "travel": 0.0, "master": ramp(low, low + 20.0), "overlay": {"r": red},
              "frames": ticks_frames(200, lambda t: state(t, 0.05, death=t))},
             {"id": 3007, "name": "Hurt", "loop": False, "travel": 0.0, "master": lambda i, n: at(high), "overlay": {"r": red},
              "frames": ticks_frames(10, lambda t: state(t))}]
    return clips


def crystal_clips(cfg):
    """End Crystal (EndCrystalModel: the glass cubes spin and bob with ageInTicks; the bedrock base shown as on the
    island, showsBottom), and the explosion tiers of EndCrystal.hurtServer (power 6) - the controller picks one."""
    def state(t):
        return {"ageInTicks": t, "showsBottom": True}

    # EndCrystalRenderer is not a living renderer (no scale(-1, -1, 1)): scale(2) . translate(0, -0.5, 0), model Y up.
    # From the living conversion used here (json y = 1.5 - y_px / 16): turn 180 deg about X, scale 2, base on the ground.
    upright = np.array([[2.0, 0, 0, 0], [0, -2.0, 0, 3.0], [0, 0, -2.0, 0], [0, 0, 0, 1.0]])
    m = lambda i, n: upright  # noqa: E731
    clips = [{"id": 3000, "name": "Idle", "loop": True, "travel": 0.0, "master": m, "frames": ticks_frames(90, lambda t: state(t))},
             {"id": 3002, "name": "Walk", "loop": True, "travel": 0.0, "master": m, "frames": ticks_frames(90, lambda t: state(t))},
             {"id": 3006, "name": "Death", "loop": False, "travel": 0.0, "master": m, "frames": ticks_frames(4, lambda t: state(t))},
             {"id": 3007, "name": "Hurt", "loop": False, "travel": 0.0, "master": m, "frames": ticks_frames(4, lambda t: state(t))}]
    for tier in range(5):
        clips.append({"id": 3010 + tier, "name": f"Explode{tier}", "loop": False, "travel": 0.0, "master": m,
                      "frames": ticks_frames(4, lambda t: state(t))})
    return clips


def golem_clips(cfg):
    return attack_ticks_clips(cfg, {"offerFlowerTick": 0})


def ravager_clips(cfg):
    return attack_ticks_clips(cfg, {"stunnedTicksRemaining": 0.0, "roarAnimation": 0.0})


PLANS = {"humanoid": humanoid_clips, "creeper": creeper_clips, "skeleton": skeleton_clips, "spider": spider_clips,
         "enderman": enderman_clips, "illager": illager_clips, "vex": vex_clips, "golem": golem_clips, "ravager": ravager_clips,
         "wither": wither_clips, "dragon": dragon_clips, "crystal": crystal_clips}


def with_hurt_variants(clips):
    """Minecraft flashes red for hurtTime 10 ticks on any hit without changing what the mob does: a '<name>Hurt'
    copy of each idle / travelling clip shows the red layer for its first 10 ticks."""
    out = list(clips)
    next_id = 3040
    for c in clips:
        if not c.get("hurt_variant"):
            continue
        n10 = int(round(10 / TICK * FPS)) + 1
        out.append({**c, "id": next_id, "name": c["name"] + "Hurt", "loop": False, "hurt_variant": False,
                    "frames": c["frames"][:n10], "overlay": {**c.get("overlay", {}), "r": red}})
        next_id += 1
    return out


def sample(cfg, model, clip, work, attached=()):
    frames_path = work / f"frames_{clip['id']}.json"
    out_path = work / f"poses_{clip['id']}.json"
    frames_path.write_text(json.dumps({"frames": clip["frames"]}))
    mc_lab.run("anim", cfg["layer"], cfg["model_class"], cfg["state_class"], frames_path, out_path, capture=True)
    poses = json.loads(out_path.read_text())["frames"]
    n = len(poses)
    rows = []
    overlay = clip.get("overlay", {})
    for i, frame in enumerate(poses):
        master = clip["master"](i, n) if clip.get("master") else np.eye(4)
        row = model.locals_(model.json_worlds(frame, master))
        for tag, _, _ in LAYERS:
            visible = overlay.get(tag)
            s = 1.0 if visible and visible(i, n) else HIDDEN
            row += [((0.0, 0.0, 0.0), (0.0, 0.0, 0.0, 1.0), (s, s, s))] * len(model.parts)
        shown = clip["item"](i, n) if clip.get("item") else (attached[0].name if attached else None)
        for a in attached:
            s = 1.0 if a.name == shown else HIDDEN
            row.append(((0.0, 0.0, 0.0), (0.0, 0.0, 0.0, 1.0), (s, s, s)))
        rows.append(row)
    return encode_clip(rows, FPS, clip["id"], cfg["dst"])


def extract(key):
    global LAYERS
    cfg = roster()[key]
    set_render_scale(cfg.get("render_scale", 1.0))
    LAYERS = OVERLAYS + tuple((sk["tag"], None, sk["texture"]) for sk in cfg.get("skins", []) + cfg.get("health_skins", []))
    dst = cfg["dst"]
    out = OUT / key
    work = out / "work"
    work.mkdir(parents=True, exist_ok=True)
    mc_lab.run("model", cfg["layer"], out / "model_src.json", capture=True)
    model = Model(json.loads((out / "model_src.json").read_text()))
    attached = attachments(model, cfg)
    (out / "skeleton.json").write_text(json.dumps(skeleton_json(model, attached), indent=1))
    names, textures = write_textures(cfg, dst, out)
    item_names, item_textures = write_item_textures(attached, dst, out)
    textures.update(item_textures)
    meshes = [mesh_json(model)] + [mesh_json(model, k) for k in range(len(LAYERS))]
    eyes = 1 if cfg.get("eyes") else 0
    if eyes:  # the eye layer: base geometry pushed out past the overlay copies, the eye texture's own material
        meshes.append(mesh_json(model, material=len(names) - 1, inflate=2 * INFLATE))
    meshes += [mesh_json(model, attachment=a, material=len(names) + i) for i, a in enumerate(attached)]
    base = meshes[0]
    dummies = []
    for did, name, part in ((100, "Head", "head"), (101, "Chest", "body")):
        bone = model.names.index(part) if part in model.names else 1
        pts = np.array([p for p, b in zip(base["positions"], base["bone_indices"]) if b[0] == bone] or [[0.0, 1.0, 0.0]])
        centre = ((pts.min(axis=0) + pts.max(axis=0)) / 2).round(4).tolist()  # model space at bind; follows the bone
        dummies.append({"id": did, "name": name, "bone": bone, "position": centre, "forward": [0.0, 0.0, -1.0], "up": [0.0, 1.0, 0.0]})
    dummy_names = {d["name"]: d["id"] for d in dummies}
    materials = [{"name": f"mc_{key}{'' if i == 0 else '_' + LAYERS[i - 1][0]}", "albedo": names[i], "normal": f"{dst}_flat_n",
                  "emissive": None, "cull": 0.0, "alpha_cutoff": 0.1} for i in range(len(names) - eyes)]
    if eyes:
        materials.append({"name": f"mc_{key}_eyes", "albedo": names[-1], "normal": f"{dst}_flat_n", "emissive": names[-1],
                          "cull": 0.0, "alpha_cutoff": 0.1})
    materials += [{"name": f"mc_{key}_item_{a.name}", "albedo": item_names[i], "normal": f"{dst}_flat_n", "emissive": None,
                   "cull": 0.0, "alpha_cutoff": 0.1} for i, a in enumerate(attached)]
    for a in attached:  # muzzle of a held item: the centre of its geometry, following the item's bone
        pts = np.array(meshes[-len(attached) + attached.index(a)]["positions"])
        dummies.append({"id": 120 + attached.index(a), "name": f"Item_{a.name}", "bone": a.bone,
                        "position": ((pts.min(axis=0) + pts.max(axis=0)) / 2).round(4).tolist(), "forward": [0.0, 0.0, -1.0], "up": [0.0, 1.0, 0.0]})
    dummy_names = {d["name"]: d["id"] for d in dummies}
    mjson = {"dst": dst, "nodes": [{"name": b["name"], "parent": b["parent"], "t": b["t"][:3], "q": b["r"], "s": b["s"][:3]}
                                   for b in json.loads((out / "skeleton.json").read_text())["bones"]],
             "meshes": meshes, "materials": materials,
             "textures": textures, "dummies": dummies, "dummy_names": dummy_names, "model_scale": 1.0, "nr_scale": 1.0,
             "body_fx": [], "model_prefab": cfg["layer"],
             "height_m": round(float(max(p[1] for p in base["positions"])), 3)}
    (out / "model.json").write_text(json.dumps(mjson))
    clips_dir = out / "clips"
    if clips_dir.exists():
        for old in clips_dir.glob("*.json"):
            old.unlink()
    clips_dir.mkdir(exist_ok=True)
    manifest, meta = [], {}
    for clip in with_health_variants(with_hurt_variants(PLANS[cfg.get("clip_plan", "humanoid")](cfg)), cfg):
        enc = sample(cfg, model, clip, work, attached)
        (clips_dir / f"{clip['id']}.json").write_text(json.dumps(enc))
        manifest.append({"anim_id": clip["id"], "duration": enc["duration"], "source_entry": clip["name"], "status": "ok"})
        meta[str(clip["id"])] = {"name": clip["name"], "duration": enc["duration"], "loop": clip["loop"],
                                 "travel_mps": round(clip["travel"], 4), "travel_dir": clip.get("travel_dir", [0.0, -1.0]), "events": []}
        print(f"clip {clip['id']} {clip['name']}: {enc['duration']:.2f} s", flush=True)
    (clips_dir / "manifest.json").write_text(json.dumps({"clips": manifest}, indent=1))
    (out / "clips.json").write_text(json.dumps(meta, indent=1))
    print(f"{key}: {len(model.parts)} parts, {sum(len(m['triangles']) for m in meshes)} triangles, height {mjson['height_m']} m -> {out}")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("key")
    extract(p.parse_args().key)
