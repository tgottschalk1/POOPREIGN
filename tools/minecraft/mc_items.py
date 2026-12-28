"""Held items for Minecraft mobs (bow, crossbow, axe ...) as polygons in the holding arm part's space.

Minecraft draws a held item with ItemInHandLayer (26.3 bytecode): the arm's pose (HumanoidModel.translateToHand), then
rotate X -90 deg, rotate Y 180 deg, translate((left ? -1 : 1) / 16, 2 / 16, -10 / 16), then the item model's display
transform for the hand (ItemTransform.apply: translate(t / 16) . rotateXYZ(r) . scale(s), left hand mirrors t.x / r.y /
r.z) and translate(-0.5, -0.5, -0.5), then the model geometry in block units. "item/generated" models are the sprite
extruded 1 px (ItemModelGenerator): a front and a back face over the whole sprite (alpha cut out) plus a side face for
every pixel edge between an opaque and a transparent texel.

    polys = item_polygons("bow", "right")   # [{"n": [...], "v": [[x, y, z, u, v] * 4]}] in arm-part pixels
"""
import io
import json
import math
import zipfile

import numpy as np
from PIL import Image

from mc_env import ENV


def _read(z, path):
    return json.loads(z.read(path))


def resolve_model(z, name):
    """Model json chain -> (texture layer0 path, display dict). Names like 'item/bow' or 'minecraft:item/bow'."""
    name = name.split(":")[-1]
    textures, display = {}, {}
    while name:
        data = _read(z, f"assets/minecraft/models/{name}.json")
        for k, v in data.get("textures", {}).items():
            textures.setdefault(k, v.split(":")[-1])
        for k, v in data.get("display", {}).items():
            display.setdefault(k, v)
        parent = data.get("parent", "").split(":")[-1]
        name = parent if parent and not parent.startswith("builtin/") else None
    return textures["layer0"], display


def rot(axis, deg):
    a = math.radians(deg)
    c, s = math.cos(a), math.sin(a)
    m = np.eye(4)
    if axis == "x":
        m[1:3, 1:3] = [[c, -s], [s, c]]
    elif axis == "y":
        m[0, 0], m[0, 2], m[2, 0], m[2, 2] = c, s, -s, c
    else:
        m[0:2, 0:2] = [[c, -s], [s, c]]
    return m


def trans(x, y, z):
    m = np.eye(4)
    m[:3, 3] = [x, y, z]
    return m


def scale(x, y, z):
    return np.diag([x, y, z, 1.0])


def hand_chain(display, hand):
    """Block-unit item coordinates -> arm-part pixel coordinates."""
    left = hand == "left"
    d = display.get(f"thirdperson_{hand}hand") or display.get("thirdperson_righthand") or {}
    t = [v / 16 for v in d.get("translation", [0, 0, 0])]
    r = list(d.get("rotation", [0, 0, 0]))
    s = d.get("scale", [1, 1, 1])
    if left and f"thirdperson_{hand}hand" not in display:
        t[0], r[1], r[2] = -t[0], -r[1], -r[2]
    item = trans(*t) @ rot("x", r[0]) @ rot("y", r[1]) @ rot("z", r[2]) @ scale(*s) @ trans(-0.5, -0.5, -0.5)
    layer = rot("x", -90) @ rot("y", 180) @ trans((-1 if left else 1) / 16, 2 / 16, -10 / 16)
    return scale(16, 16, 16) @ layer @ item


def sprite(z, texture):
    return Image.open(io.BytesIO(z.read(f"assets/minecraft/textures/{texture}.png"))).convert("RGBA")


def generated_quads(img):
    """ItemModelGenerator: quads in model pixels (0..16) with uv in 0..1 of the sprite."""
    w, h = img.size
    a = np.asarray(img)[..., 3] > 0
    k = 16.0 / w
    quads = []
    # front (south, +z) and back (north, -z, mirrored u)
    quads.append(([0, 0, 1], [(0, 0, 8.5, 0, 1), (16, 0, 8.5, 1, 1), (16, 16, 8.5, 1, 0), (0, 16, 8.5, 0, 0)]))
    quads.append(([0, 0, -1], [(16, 0, 7.5, 1, 1), (0, 0, 7.5, 0, 1), (0, 16, 7.5, 0, 0), (16, 16, 7.5, 1, 0)]))

    def opaque(x, y):
        return 0 <= x < w and 0 <= y < h and a[y, x]

    for y in range(h):
        for x in range(w):
            if not a[y, x]:
                continue
            u0, u1, v0, v1 = x / w, (x + 1) / w, y / h, (y + 1) / h
            x0, x1 = x * k, (x + 1) * k
            y1, y0 = 16 - y * k, 16 - (y + 1) * k  # texture row 0 is the top
            uc, vc = (u0 + u1) / 2, (v0 + v1) / 2
            if not opaque(x, y - 1):  # up
                quads.append(([0, 1, 0], [(x0, y1, 7.5, u0, v0), (x0, y1, 8.5, u0, v1), (x1, y1, 8.5, u1, v1), (x1, y1, 7.5, u1, v0)]))
            if not opaque(x, y + 1):  # down
                quads.append(([0, -1, 0], [(x0, y0, 8.5, u0, v0), (x0, y0, 7.5, u0, v1), (x1, y0, 7.5, u1, v1), (x1, y0, 8.5, u1, v0)]))
            if not opaque(x - 1, y):  # west
                quads.append(([-1, 0, 0], [(x0, y0, 7.5, u0, v1), (x0, y0, 8.5, uc, v1), (x0, y1, 8.5, uc, v0), (x0, y1, 7.5, u0, v0)]))
            if not opaque(x + 1, y):  # east
                quads.append(([1, 0, 0], [(x1, y0, 8.5, uc, v1), (x1, y0, 7.5, u1, v1), (x1, y1, 7.5, u1, v0), (x1, y1, 8.5, uc, v0)]))
    return quads


def item_polygons(model_name, hand="right"):
    """(polygons in arm-part pixel space, texture path, sprite image) for an item model."""
    with zipfile.ZipFile(ENV.jar) as z:
        texture, display = resolve_model(z, f"item/{model_name}")
        img = sprite(z, texture)
    chain = hand_chain(display, hand)
    polys = []
    for n, verts in generated_quads(img):
        pts = [chain @ np.array([vx / 16, vy / 16, vz / 16, 1.0]) for vx, vy, vz, _, _ in verts]
        nn = chain[:3, :3] @ np.array(n, float)
        nn = nn / max(np.linalg.norm(nn), 1e-9)
        polys.append({"n": [round(float(c), 5) for c in nn],
                      "v": [[round(float(p[0]), 5), round(float(p[1]), 5), round(float(p[2]), 5), uu, vv] for p, (_, _, _, uu, vv) in zip(pts, verts)]})
    return polys, texture, img
