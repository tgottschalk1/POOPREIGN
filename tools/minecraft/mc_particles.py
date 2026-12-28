"""Install Minecraft's particle sprites for the Boss Lab overlay (lab::mc_fx).

    tools/.venv/Scripts/python.exe tools/minecraft/mc_particles.py

Every particle definition in the 26.3 jar (assets/minecraft/particles/<type>.json: its sprite frames) and its
textures (assets/minecraft/textures/particle/*.png) -> mod/vfx/minecraft/<texture>.etdi (upscaled nearest-neighbour
to at least 64 px, so the overlay's filtering keeps the pixels) + particles.json {type: [frames]}.
Built from the owner's install; the files are not committed.
"""
import io
import json
from pathlib import Path
import struct
import sys
import zipfile

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent))
from mc_env import ENV, ROOT  # noqa: E402

OUT = ROOT / "mod/vfx/minecraft"
MIN_SIZE = 64


def etdi(img):
    img = img.convert("RGBA")
    k = max(1, MIN_SIZE // max(1, min(img.size)))
    if k > 1:
        img = img.resize((img.width * k, img.height * k), Image.NEAREST)
    return b"ETDI" + struct.pack("<II", img.width, img.height) + img.tobytes("raw", "RGBA")


def install():
    OUT.mkdir(parents=True, exist_ok=True)
    table, written = {}, set()
    with zipfile.ZipFile(ENV.jar) as z:
        names = set(z.namelist())
        for n in sorted(names):
            if not (n.startswith("assets/minecraft/particles/") and n.endswith(".json")):
                continue
            frames = [t.split(":")[-1] for t in json.loads(z.read(n)).get("textures", [])]
            ok = []
            for f in frames:
                png = f"assets/minecraft/textures/particle/{f}.png"
                if png not in names:
                    continue
                if f not in written:
                    (OUT / (f.replace("/", "_") + ".etdi")).write_bytes(etdi(Image.open(io.BytesIO(z.read(png)))))
                    written.add(f)
                ok.append(f.replace("/", "_"))
            if ok:
                table[Path(n).stem] = ok
    (OUT / "particles.json").write_text(json.dumps(table, indent=1))
    print(f"{len(table)} particle types, {len(written)} sprites -> {OUT}")


# Projectile / effect entities drawn by the overlay as 3D models (lab::mc_fx): the game's baked model layer (McLab
# model) with every part's initial pose applied, in block units, and its texture.
MODELS = {"arrow": ("minecraft:arrow#main", "assets/minecraft/textures/entity/projectiles/arrow.png")}


def install_models():
    import numpy as np
    import mc_lab
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from mc_extract import part_local
    out = OUT / "models"
    out.mkdir(parents=True, exist_ok=True)
    work = ROOT / "extracted/minecraft/models"
    work.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(ENV.jar) as z:
        for name, (layer, texture) in MODELS.items():
            src = work / f"{name}.json"
            mc_lab.run("model", layer, src, capture=True)
            parts = json.loads(src.read_text())["parts"]
            worlds, quads = [], []
            for p in parts:
                local = part_local([*p["pos"], *p["rot"], *p["scale"], 1])
                worlds.append(worlds[p["parent"]] @ local if p["parent"] >= 0 else local)
                for cube in p["cubes"]:
                    for poly in cube["polys"]:
                        if len(poly["v"]) != 4:
                            continue
                        quads.append([[*(worlds[-1] @ np.array([v[0], v[1], v[2], 1.0]))[:3] / 16, v[3], v[4]] for v in poly["v"]])
            tex = f"model_{name}"
            (OUT / f"{tex}.etdi").write_bytes(etdi(Image.open(io.BytesIO(z.read(texture)))))
            (out / f"{name}.json").write_text(json.dumps({"texture": tex, "quads": [[[round(float(c), 5) for c in v] for v in q] for q in quads]}))
            print(f"model {name}: {len(quads)} quads")


# Animated effect entities: the model posed by its own setupAnim per frame (McLab anim), then the renderer's transform,
# baked upright in block units (origin at the feet, Y up); lab::mc_fx turns them by the entity's yaw.
#   evoker_fangs  EvokerFangsRenderer: scale(-1, -1, 1), translate(0, -1.501, 0); biteProgress 0..1 -> evoker_fangs_<k>
ANIMATED = {"evoker_fangs": ("minecraft:evoker_fangs#main", "assets/minecraft/textures/entity/illager/evoker_fangs.png",
                             "net.minecraft.client.model.effects.EvokerFangsModel",
                             "net.minecraft.client.renderer.entity.state.EvokerFangsRenderState",
                             [{"biteProgress": k / 10} for k in range(11)]),
            # WitherSkullRenderer: scale(-1, -1, 1); the black skull (wither.png) and the dangerous blue one
            "wither_skull": ("minecraft:wither_skull#main", "assets/minecraft/textures/entity/wither/wither.png",
                             "net.minecraft.client.model.object.skull.SkullModel", None, [{}]),
            "wither_skull_blue": ("minecraft:wither_skull#main", "assets/minecraft/textures/entity/wither/wither_invulnerable.png",
                                  "net.minecraft.client.model.object.skull.SkullModel", None, [{}])}


def install_animated():
    import numpy as np
    import mc_lab
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from mc_extract import part_local
    out = OUT / "models"
    out.mkdir(parents=True, exist_ok=True)
    work = ROOT / "extracted/minecraft/models"
    work.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(ENV.jar) as z:
        for name, (layer, texture, model_class, state_class, frames) in ANIMATED.items():
            src = work / f"{name}.json"
            mc_lab.run("model", layer, src, capture=True)
            parts = json.loads(src.read_text())["parts"]
            if state_class:
                (work / f"{name}_frames.json").write_text(json.dumps({"frames": frames}))
                mc_lab.run("anim", layer, model_class, state_class, work / f"{name}_frames.json", work / f"{name}_poses.json", capture=True)
                poses = json.loads((work / f"{name}_poses.json").read_text())["frames"]
            else:  # a static model: the baked rest pose
                poses = [[[*p["pos"], *p["rot"], *p["scale"], 1] for p in parts]]
            tex = f"model_{name}"
            (OUT / f"{tex}.etdi").write_bytes(etdi(Image.open(io.BytesIO(z.read(texture)))))
            for k, pose in enumerate(poses):
                worlds, quads = [], []
                for p, pp in zip(parts, pose):
                    local = part_local(pp)
                    worlds.append(worlds[p["parent"]] @ local if p["parent"] >= 0 else local)
                    for cube in p["cubes"]:
                        for poly in cube["polys"]:
                            if len(poly["v"]) != 4:
                                continue
                            q = []
                            for v in poly["v"]:
                                w = (worlds[-1] @ np.array([v[0], v[1], v[2], 1.0]))[:3] / 16
                                feet = 1.501 if state_class else 0.0  # skulls: no feet translate (centred on the entity)
                                q.append([-w[0], feet - w[1], w[2], v[3], v[4]])  # scale(-1, -1, 1) . translate(0, -feet, 0)
                            quads.append(q)
                (out / f"{name}_{k}.json").write_text(json.dumps({"texture": tex, "upright": True,
                                                                   "quads": [[[round(float(c), 5) for c in v] for v in q] for q in quads]}))
            print(f"animated {name}: {len(poses)} frames")


# Billboard projectiles (DragonFireballRenderer: one camera-facing quad of the texture, scaled 2): written as a model
# with "billboard" set and its half size; lab::mc_fx turns it to the camera.
BILLBOARDS = {"dragon_fireball": ("assets/minecraft/textures/entity/enderdragon/dragon_fireball.png", 1.0)}


def install_billboards():
    out = OUT / "models"
    out.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(ENV.jar) as z:
        for name, (texture, half) in BILLBOARDS.items():
            tex = f"model_{name}"
            (OUT / f"{tex}.etdi").write_bytes(etdi(Image.open(io.BytesIO(z.read(texture)))))
            quad = [[-half, -half, 0, 0, 1], [half, -half, 0, 1, 1], [half, half, 0, 1, 0], [-half, half, 0, 0, 0]]
            (out / f"{name}_0.json").write_text(json.dumps({"texture": tex, "billboard": True, "quads": [quad]}))
            print(f"billboard {name}")


if __name__ == "__main__":
    install()
    install_models()
    install_animated()
    install_billboards()
