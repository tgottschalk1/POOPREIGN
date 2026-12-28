"""Export a RoR2 character's effect prefabs as Unity source objects for the
shared source runtime (src/hk: Unity transforms, ParticleSystem simulation,
materials, meshes), instead of converting them to Nightreign FXR.

    tools/.venv/Scripts/python.exe tools/ror2/export_effects.py lemurian [beetle ...]

Reads bosses/RiskOfRain2/<Name>/ror2.json for every effect the skills use
(vfx entries: fx / ghost / impact names) plus the death effect, loads their
Addressables prefabs from the owner's RoR2 install (read-only) and writes
extracted/ror2/<key>/effects/world.json (+ textures). The world has no scene:
every effect is a prefab template listed in "effects" {name: object id}, which
the DLL instantiates at the character's dummy points when the source state
fires it. Nothing is written to the RoR2 folder.
"""
import argparse
import json
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(ROOT / "tools/hollow_knight"))
import ror2_unity as u  # noqa: E402
from ror2_vfx import Loader  # noqa: E402
from export_world import Exporter  # noqa: E402

DATA = u.ROR2 / "Risk of Rain 2_Data"


def builtin_mesh(name):
    """Unity built-in primitive meshes (unit size, Unity winding), with UVs."""
    import math
    verts, uvs, tris, normals = [], [], [], []
    if name in ("Quad", "Plane"):
        h = 0.5 if name == "Quad" else 5.0
        if name == "Quad":
            verts = [[-h, -h, 0], [h, -h, 0], [-h, h, 0], [h, h, 0]]; normals = [[0, 0, -1]] * 4
        else:
            verts = [[-h, 0, -h], [h, 0, -h], [-h, 0, h], [h, 0, h]]; normals = [[0, 1, 0]] * 4
        uvs = [[0, 0], [1, 0], [0, 1], [1, 1]]
        tris = [[0, 2, 1], [2, 3, 1]]
    elif name == "Cube":
        faces = [((0, 0, 1), (1, 0, 0), (0, 1, 0)), ((0, 0, -1), (-1, 0, 0), (0, 1, 0)), ((1, 0, 0), (0, 0, -1), (0, 1, 0)),
                 ((-1, 0, 0), (0, 0, 1), (0, 1, 0)), ((0, 1, 0), (1, 0, 0), (0, 0, -1)), ((0, -1, 0), (1, 0, 0), (0, 0, 1))]
        for n, u, v in faces:
            base = len(verts)
            for a, b in ((-1, -1), (1, -1), (-1, 1), (1, 1)):
                verts.append([0.5 * (n[i] + a * u[i] + b * v[i]) for i in range(3)]); normals.append(list(n)); uvs.append([(a + 1) / 2, (b + 1) / 2])
            tris += [[base, base + 2, base + 1], [base + 2, base + 3, base + 1]]
    else:  # Sphere / Capsule / Cylinder as a UV sphere / tube of radius 0.5 (height 2 for capsule and cylinder)
        rings, segs = 16, 24
        for r in range(rings + 1):
            t = r / rings
            phi = math.pi * t
            for sgm in range(segs + 1):
                th = 2 * math.pi * sgm / segs
                if name == "Sphere":
                    x, y, z = 0.5 * math.sin(phi) * math.cos(th), 0.5 * math.cos(phi), 0.5 * math.sin(phi) * math.sin(th)
                    n = [2 * x, 2 * y, 2 * z]
                else:
                    x, y, z = 0.5 * math.cos(th), 1.0 - 2.0 * t, 0.5 * math.sin(th)
                    n = [math.cos(th), 0, math.sin(th)]
                verts.append([x, y, z]); normals.append(n); uvs.append([sgm / segs, 1 - t])
        for r in range(rings):
            for sgm in range(segs):
                a = r * (segs + 1) + sgm; b = a + segs + 1
                tris += [[a, a + 1, b], [b, a + 1, b + 1]]
    return {"name": name, "vertices": verts, "normals": normals, "triangles": tris, "uvs": uvs, "builtin": True}


class RoR2Exporter(Exporter):
    """Exporter whose references load the RoR2 bundle that holds them (CAB index)."""
    export_meshes = True  # MeshFilter geometry (projectile ghost models: Clay pot, Titan rock, Grandparent boulder)

    def __init__(self, loader, *args, **kwargs):
        self.loader = loader
        super().__init__(*args, **kwargs)

    BUILTIN = {10202: "Cube", 10206: "Cylinder", 10207: "Sphere", 10208: "Capsule", 10209: "Plane", 10210: "Quad"}

    def ref(self, owner, pointer):
        """Unity's built-in meshes live in "unity default resources" (in no bundle): synthesise them."""
        if isinstance(pointer, dict) and pointer.get("m_FileID") and pointer.get("m_PathID") in self.BUILTIN:
            try:
                ext = owner.assets_file.externals[pointer["m_FileID"] - 1].path.lower()
            except Exception:
                ext = ""
            if "unity default resources" in ext or "unity_builtin_extra" in ext:
                name = self.BUILTIN[pointer["m_PathID"]]
                key = "builtin:" + name
                if key not in self.meshes:
                    self.meshes[key] = builtin_mesh(name)
                return {"asset": key, "type": "Mesh"}
        return super().ref(owner, pointer)

    def deref(self, owner, pointer):
        if not isinstance(pointer, dict) or not pointer.get("m_PathID"):
            return None
        target = self.loader.deref(owner, pointer)
        if target is None:
            self.failures.append(f"deref {pointer} from {owner.assets_file.name}")
        return target


def finite(value):
    """JSON for C++: Unity serialises Infinity/NaN in some fields (maximumValidRadius)."""
    if isinstance(value, float):
        if value != value:
            return 0.0
        if value in (float("inf"), float("-inf")):
            return 3.0e38 if value > 0 else -3.0e38
        return value
    if isinstance(value, dict):
        return {k: finite(v) for k, v in value.items()}
    if isinstance(value, list):
        return [finite(v) for v in value]
    return value


def roster():
    return json.loads((ROOT / "data/ror2_roster.json").read_text(encoding="utf-8"))


def character_dir(key):
    entry = json.loads((ROOT / "data/ror2_roster.json").read_text(encoding="utf-8"))["models"].get(key)
    if entry and entry.get("folder") and (ROOT / "bosses/RiskOfRain2" / entry["folder"] / "ror2.json").exists():
        return ROOT / "bosses/RiskOfRain2" / entry["folder"]
    for d in (ROOT / "bosses/RiskOfRain2").iterdir():
        cfg = d / "ror2.json"
        if not cfg.exists():
            continue
        if d.name.lower() == key.replace("_", "").lower():
            return d
    for entry in roster().get("characters", roster().get("roster", [])):
        if isinstance(entry, dict) and entry.get("key") == key and entry.get("folder"):
            return ROOT / "bosses/RiskOfRain2" / entry["folder"]
    raise SystemExit(f"no bosses/RiskOfRain2/<Name>/ror2.json for {key}")


def effect_names(cfg):
    names = []
    def add(n):
        if isinstance(n, str) and n and n not in names:
            names.append(n)
    for skill in cfg.get("skills", {}).values():
        for step in skill.get("steps", []):
            for ev in step.get("vfx", []):
                for field in ("fx", "ghost", "impact", "muzzle", "tracer", "hit"):
                    add(ev.get(field))
            for h in step.get("hits", []):  # the hit runtime's projectile ghosts / impacts (source_attacks)
                add(h.get("ghost"))
                add(h.get("impact"))
                add(h.get("hit_fx"))
                add(h.get("fx"))
    death = cfg.get("death_fx")
    if isinstance(death, dict):
        add(death.get("fx"))
    elif isinstance(death, list):
        for d in death:
            add(d.get("fx") if isinstance(d, dict) else d)
    else:
        add(death)
    return names


def strider_leg(loader, exporter, key):
    """Clay Dunestrider's leg line (ror2_extract.strider_legs): one FakeFoot LineRenderer of the body prefab as an effect
    template "StriderLeg" with the skin's leg material (matGooTrailLegs, Opaque Cloud Remap; the prefab's own renderer
    has no material - ModelSkinController assigns it). The DLL spawns one per foot and sets its bezier points every
    frame (lab::Ror2Controller legs, ror2fx::SetLinePoints). Only that one object is exported, not the body."""
    mp = ROOT / "extracted/ror2" / key / "model.json"
    legs = json.loads(mp.read_text()).get("strider_legs") if mp.exists() else None
    if not legs:
        return None
    entry = roster()["models"].get(key) or {}
    body = loader.prefab(entry.get("body", ""))
    if body is None:
        print(f"  StriderLeg: body prefab {entry.get('body')} not found", flush=True)
        return None
    body = body.read() if hasattr(body, "read") else body
    go = next((g for g, _ in u.walk(body) if g.m_Name == legs["line"]["object"]), None)
    lr = u.component(go, "LineRenderer") if go is not None else None
    mat = loader.material(legs["line"].get("material") or "")
    if lr is None or mat is None:
        print(f"  StriderLeg: line {legs['line']['object']} / material {legs['line'].get('material')} not found", flush=True)
        return None
    comp = exporter.component(lr)
    comp["materials"] = [exporter.material(mat)]
    comp["positions"] = []
    # owner 2026-12-14: the legs read gray, RoR2's are black clay -> darken the line's vertex colour (Cloud Remap multiplies it in)
    comp["color_keys"] = [[0.0, 0.04, 0.04, 0.04], [1.0, 0.04, 0.04, 0.04]]
    oid = f"strider_leg:{key}"
    exporter.objects[oid] = {"name": "StriderLeg", "parent": None, "active": True, "layer": 0, "tag": 0, "prefab": True,
                             "components": [comp], "children": [], "position": [0.0, 0.0, 0.0],
                             "rotation": [0.0, 0.0, 0.0, 1.0], "scale": [1.0, 1.0, 1.0]}
    return oid


def body_effects(loader, exporter, key):
    """The body's own always-on particle systems (Lesser / Greater Wisp fire, Dunestrider ear fires, Titan eye glow,
    Imp Overlord dust, Vagrant lightning, Grandparent connectors, Magma Worm magma; ror2_extract body_fx) as effect
    templates "body:<name>". They were drawn by the old 2D sprite overlay (lab::vfx), which has no depth and draws over
    everything including the HUD (owner 2026-11-20: "the fire on the wisps is fully visible even when the mask should
    be covering it"). Each template is a wrapper root (identity, spawned at the dummy with the body's yaw) holding the
    object's subtree at its rest rotation / scale relative to the body, so emitter shapes keep their direction; the
    skin's material fills renderers whose prefab material is empty (ModelSkinController assigns it). {name: oid}."""
    import numpy as np
    mp = ROOT / "extracted/ror2" / key / "model.json"
    fx = json.loads(mp.read_text()).get("body_fx", []) if mp.exists() else []
    fx = [b for b in fx if b.get("kind") == "particles"]
    if not fx:
        return {}
    entry = roster()["models"].get(key) or {}
    body = loader.prefab(entry.get("body", ""))
    if body is None:
        return {}
    body = body.read() if hasattr(body, "read") else body
    mdl = next((g for g, _ in u.walk(body) if g.m_Name == entry.get("mdl")), None)
    if mdl is None:
        return {}
    out = {}
    for b in fx:
        name = "body:" + b["name"]
        if name in out:
            continue
        go = next((g for g, _ in u.walk(mdl) if u.path_of(g, mdl) == b["path"]), None)
        if go is None:
            print(f"  {name}: {b['path']} not found", flush=True)
            continue
        reader = go.object_reader
        m = u.world_matrix(go, stop=body)
        _, q, sc = u.decompose(m)
        before = set(exporter.objects)
        exporter.root_of = lambda g, _r=reader: _r  # export this subtree only, not the whole body hierarchy
        try:
            exporter.export_hierarchy(reader, False)
        finally:
            del exporter.root_of
        top = exporter.oid(reader)
        node = exporter.objects[top]
        node["position"] = [0.0, 0.0, 0.0]
        node["rotation"] = [float(x) for x in q]
        node["scale"] = [float(abs(x)) for x in sc]
        mat = loader.material(b["material"]) if b.get("material") else None
        for oid in set(exporter.objects) - before:
            for c in exporter.objects[oid]["components"]:
                if c.get("type") in ("ParticleSystemRenderer", "LineRenderer", "TrailRenderer", "MeshRenderer") and \
                        mat is not None and not any(c.get("materials") or []):
                    c["materials"] = [exporter.material(mat)]
        wrap = f"body_fx:{key}:{b['name']}"
        node["parent"] = wrap
        exporter.objects[wrap] = {"name": name, "parent": None, "active": True, "layer": 0, "tag": 0, "prefab": True,
                                  "components": [], "children": [top], "position": [0.0, 0.0, 0.0],
                                  "rotation": [0.0, 0.0, 0.0, 1.0], "scale": [1.0, 1.0, 1.0]}
        out[name] = wrap
        print(f"  {name}: {len(set(exporter.objects) - before)} objects (material {b.get('material')})", flush=True)
    return out


def export(key, *, folder=None, out=None, keep=()):
    started = time.time()
    folder = folder or character_dir(key)
    cfg = json.loads((folder / "ror2.json").read_text(encoding="utf-8"))
    names = effect_names(cfg)
    names.extend(n for n in keep if n not in names)
    loader = Loader()
    roots = {}
    for name in names:
        go = loader.prefab(name)
        if go is None:
            print(f"  {name}: prefab not found", flush=True)
            continue
        roots[name] = go
    out = out or ROOT / "extracted/ror2" / key / "effects"
    empty_globals = ROOT / "extracted/ror2/no_playmaker_globals.json"
    empty_globals.parent.mkdir(parents=True, exist_ok=True)
    if not empty_globals.exists():
        empty_globals.write_text("{}", encoding="utf-8")
    exporter = RoR2Exporter(loader, DATA, "ror2_effects", environment=loader.env, scene_files=set(), globals_cache=empty_globals)
    for go in roots.values():
        exporter.queue.append(go)
    exporter.out = out  # material textures are written as they are referenced
    out.mkdir(parents=True, exist_ok=True)
    leg = strider_leg(loader, exporter, key)
    body_fx = body_effects(loader, exporter, key)
    world = exporter.run(out)
    world["source_game"] = "ror2"
    world["effects"] = {name: exporter.oid(go) for name, go in roots.items()}
    if leg:
        world["effects"]["StriderLeg"] = leg
    world["effects"].update(body_fx)
    world = finite(world)
    (out / "world.json").write_text(json.dumps(world, separators=(",", ":"), allow_nan=False), encoding="utf-8")
    systems = sum(1 for o in world["objects"].values() for c in o["components"] if c.get("type") == "ParticleSystem")
    print(f"{key}: {len(roots)}/{len(names)} effects, {len(world['objects'])} objects, {systems} particle systems, "
          f"{len(world['textures'])} textures, {len(world['meshes'])} meshes, {len(world['failures'])} failures "
          f"({time.time() - started:.0f}s)", flush=True)
    for f in world["failures"][:12]:
        print("   ", f)
    return world


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("keys", nargs="+")
    for key in ap.parse_args().keys:
        export(key)


if __name__ == "__main__":
    main()
