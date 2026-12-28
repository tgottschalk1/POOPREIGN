"""Valheim projectile models for the Boss Lab overlay (lab::mc_fx Ballistic): the projectile prefab's own meshes
(MeshFilter + MeshRenderer, LOD0) baked to the overlay's model format - triangles as quads (fourth corner repeated),
metres, the projectile's local axes (Unity: +Z = flight direction) - and its main texture as .etdi.

    tools/.venv/Scripts/python.exe tools/valheim/vh_fx.py <creature prefab>   (e.g. Assets/Characters/Troll/Troll.prefab)

Writes mod/vfx/minecraft/models/vh_<projectile>_0.json + mod/vfx/minecraft/model_vh_<projectile>.etdi (the overlay's
folder; built from the owner's install, not committed). Used by build_valheim_enemy.py.
"""
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "ror2"))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "minecraft"))
import vh_unity as vu  # noqa: E402
import vh_items  # noqa: E402
import ror2_unity as u  # noqa: E402
from ror2_extract import texture_image, material_info  # noqa: E402
from mc_particles import OUT, etdi  # noqa: E402


def _component(go, name):
    for c in vu.components(go):
        r = c.deref()
        if r.type.name == name:
            return r
    return None


def _texture(env, mat, slot="_MainTex"):
    _, tex, _, _ = material_info(mat)
    ptr = tex.get(slot)
    if not ptr or not ptr.get("m_PathID"):
        return None
    af = mat.assets_file
    if ptr["m_FileID"] == 0:
        reader = af.objects.get(ptr["m_PathID"])
    else:
        ext = af.externals[ptr["m_FileID"] - 1].path.rsplit("/", 1)[-1].lower()
        target = next((f for n, f in env.cabs.items() if n.lower() == ext), None)
        reader = target.objects.get(ptr["m_PathID"]) if target else None
    return texture_image(reader) if reader is not None else None


def bake(env, go, name, max_tris=600):
    """The visible meshes under `go` (no LOD1+, no colliders) -> overlay model `name`; returns its radius (m)."""
    from UnityPy.helpers.MeshHelper import MeshHandler
    quads, texture = [], None
    for node, _ in vu.walk(go):
        if "lod1" in node.m_Name.lower() or "lod2" in node.m_Name.lower() or not node.m_IsActive:
            continue
        mf, mr = _component(node, "MeshFilter"), _component(node, "MeshRenderer")
        if mf is None or mr is None:
            continue
        mesh = mf.read().m_Mesh.read()
        h = MeshHandler(mesh)
        h.process()
        world = u.world_matrix(node, stop=go)
        verts = (np.c_[np.array(h.m_Vertices), np.ones(len(h.m_Vertices))] @ world.T)[:, :3]
        uv = h.m_UV0 or [(0, 0)] * len(verts)
        mats = [m.deref() for m in mr.read().m_Materials]
        if texture is None and mats:
            texture = _texture(env, mats[0])
        for faces in h.get_triangles()[:1]:  # first sub-mesh (the textured body)
            step = max(1, len(faces) // max_tris)
            for f in faces[::step]:
                q = [[*map(float, verts[v]), float(uv[v][0]), 1.0 - float(uv[v][1])] for v in f]
                quads.append(q + [q[2]])
    if not quads or texture is None:
        return billboard(env, go, name)
    out = OUT / "models"
    out.mkdir(parents=True, exist_ok=True)
    tex = f"model_{name}"
    (OUT / f"{tex}.etdi").write_bytes(etdi(texture.resize((min(256, texture.width), min(256, texture.height)))))
    (out / f"{name}_0.json").write_text(json.dumps({"texture": tex, "mesh": True,
                                                    "quads": [[[round(c, 4) for c in v] for v in q] for q in quads]}))
    radius = max(max(abs(c) for c in v[:3]) for q in quads for v in q)
    print(f"model {name}: {len(quads)} triangles, radius {radius:.2f} m")
    return radius


def billboard(env, go, name):
    """A projectile drawn only by particles: its first particle renderer's texture (the first sheet tile) as one
    camera-facing quad of the particles' start size; returns its radius (m)."""
    for node, _ in vu.walk(go):
        pr, ps = _component(node, "ParticleSystemRenderer"), _component(node, "ParticleSystem")
        if pr is None or ps is None or not node.m_IsActive:
            continue
        mats = [m.deref() for m in pr.read().m_Materials if m.m_PathID]
        img = _texture(env, mats[0]) if mats else None
        if img is None:
            continue
        t = ps.read_typetree()
        uvm = t.get("UVModule", {})
        if uvm.get("enabled"):
            tx, ty = max(1, int(uvm.get("tilesX", 1))), max(1, int(uvm.get("tilesY", 1)))
            img = img.crop((0, 0, img.width // tx, img.height // ty))
        size = t.get("InitialModule", {}).get("startSize", {})
        half = max(0.15, min(1.5, float(size.get("scalar", 0.5) if isinstance(size, dict) else 0.5) * 0.5))
        out = OUT / "models"
        out.mkdir(parents=True, exist_ok=True)
        tex = f"model_{name}"
        (OUT / f"{tex}.etdi").write_bytes(etdi(img.resize((min(128, img.width), min(128, img.height)))))
        quad = [[-half, -half, 0, 0, 1], [half, -half, 0, 1, 1], [half, half, 0, 1, 0], [-half, half, 0, 0, 0]]
        (out / f"{name}_0.json").write_text(json.dumps({"texture": tex, "billboard": True, "quads": [quad]}))
        print(f"billboard {name}: half size {half:.2f} m ({node.m_Name})")
        return half
    raise ValueError(f"{name}: no textured mesh or particles")


def projectiles(prefab_path, env=None):
    """{projectile prefab name: overlay model name} for every projectile the creature's weapons fire."""
    env = env or vu.load_for(prefab_path)
    root = vu.prefab(env, prefab_path)
    hum = vu.script_reader(root, "Humanoid")
    t = hum.read_typetree()
    ptrs = list(t.get("m_defaultItems", [])) + list(t.get("m_randomWeapon", [])) + [p for s in t.get("m_randomSets", []) for p in s["m_items"]]
    out = {}
    for ptr in ptrs:
        item_go = vh_items.deref_go(hum, ptr)
        idr = vu.script_reader(item_go, "ItemDrop") if item_go is not None else None
        if idr is None:
            continue
        proj = idr.read_typetree()["m_itemData"]["m_shared"].get("m_attack", {}).get("m_attackProjectile")
        pgo = vh_items.deref_go(idr, proj) if proj and proj.get("m_PathID") else None
        if pgo is None or pgo.m_Name in out:
            continue
        name = f"vh_{pgo.m_Name.lower()}"
        try:
            bake(env, pgo, name)
            out[pgo.m_Name] = name
        except ValueError as e:
            print(f"WARNING {e}")
    return out


if __name__ == "__main__":
    print(projectiles(sys.argv[1]))
