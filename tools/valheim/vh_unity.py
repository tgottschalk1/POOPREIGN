"""UnityPy helpers for Valheim's SoftRef bundles: load the bundle holding an asset path together with the bundles it
depends on, find a prefab root by its container path, walk GameObjects, read MonoBehaviour fields (typetrees from the
game's own assemblies, valheim_Data/Managed)."""
import json
import sys
from pathlib import Path

import UnityPy

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "ror2"))
from vh_env import OUT, VH  # noqa: E402
import ror2_unity as ru  # noqa: E402  (shared Unity math / walk helpers)

_deps = None
_generator = None


def deps():
    global _deps
    if _deps is None:
        _deps = json.loads((OUT / "bundle_deps.json").read_text())
    return _deps


def _typetree_generator():
    """MonoBehaviour fields: Valheim bundles carry no typetrees for scripts, so they come from the game's assemblies."""
    global _generator
    if _generator is None:
        from UnityPy.helpers.TypeTreeGenerator import TypeTreeGenerator
        _generator = TypeTreeGenerator("6000.0.75f1")
        _generator.load_local_dll_folder(str(VH.managed))
    return _generator


def load_for(*asset_paths, extra=()):
    """The bundles holding these asset paths plus their dependencies (recursively), as one environment."""
    want, todo = set(), [VH.bundle_of(p).name for p in asset_paths] + list(extra)
    while todo:
        b = todo.pop()
        if b in want:
            continue
        want.add(b)
        cabs = deps()["cabs"]
        todo += [cabs[c] for c in deps()["externals"].get(b, []) if c in cabs and cabs[c] not in want]
    env = UnityPy.load(*[str(VH.bundles / b) for b in sorted(want)])
    try:
        env.typetree_generator = _typetree_generator()
    except Exception as e:  # noqa: BLE001
        print(f"typetree generator unavailable: {e}")
    return env


def prefab(env, asset_path):
    for o in env.objects:
        if o.type.name != "AssetBundle":
            continue
        for path, info in o.read().m_Container:
            if path == asset_path:
                obj = info.asset.deref()
                if obj.type.name == "GameObject":
                    return obj.read()
    raise KeyError(asset_path)


walk = ru.walk
components = ru.components
transform = ru.transform
children = ru.children
path_of = ru.path_of
world_matrix = ru.world_matrix
local_matrix = ru.local_matrix
local_trs = ru.local_trs


def script_name(mono):
    try:
        return mono.m_Script.read().m_Name
    except Exception:  # noqa: BLE001
        return "?"


def tree(reader):
    try:
        return reader.read_typetree()
    except Exception as e:  # noqa: BLE001
        return {"error": str(e)}


def scripts(go):
    """{script name: field dict} of a GameObject's MonoBehaviours."""
    out = {}
    for c in components(go):
        r = c.deref()
        if r.type.name == "MonoBehaviour":
            out[script_name(r.read())] = tree(r)
    return out


def script_reader(go, name):
    for c in components(go):
        r = c.deref()
        if r.type.name == "MonoBehaviour" and script_name(r.read()) == name:
            return r
    return None
