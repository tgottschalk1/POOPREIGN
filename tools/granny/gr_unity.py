"""Read Granny's (Unity 6000.0.58f2, IL2CPP) scenes with UnityPy, script fields from the IL2CPP type trees.

    tools/.venv/Scripts/python.exe tools/granny/gr_unity.py values <Script> [<Script>...]   -> scene component values

The owner's Steam install is only read. Script layouts come from GameAssembly.dll + global-metadata.dat
(TypeTreeGenerator.load_il2cpp), so MonoBehaviour fields read like any other object; object references are resolved
to "<Type> <name>" for reading.
"""
import json
from pathlib import Path
import sys

import UnityPy

ROOT = Path(__file__).resolve().parents[2]
GAME = Path(r"C:\Program Files (x86)\Steam\steamapps\common\Granny")
DATA = GAME / "Granny_Data"
OUT = ROOT / "extracted/granny"
UNITY = "6000.0.58f2"
_generator = None


def generator():
    global _generator
    if _generator is None:
        from UnityPy.helpers.TypeTreeGenerator import TypeTreeGenerator
        _generator = TypeTreeGenerator(UNITY)
        _generator.load_il2cpp((GAME / "GameAssembly.dll").read_bytes(), (DATA / "il2cpp_data/Metadata/global-metadata.dat").read_bytes())
    return _generator


def load(*names):
    """The game's serialized files (level1..3, sharedassets*, resources) as one environment."""
    if names:
        names = ("globalgamemanagers", "globalgamemanagers.assets", *names)
    files = [str(DATA / n) for n in names] if names else [str(p) for p in sorted(DATA.iterdir())
                                                           if p.is_file() and (p.name.startswith(("level", "sharedassets", "resources", "globalgamemanagers")))]
    env = UnityPy.load(*files)
    env.typetree_generator = generator()
    return env


def script_of(obj, scripts):
    """The MonoScript a MonoBehaviour runs, from its raw header (m_GameObject PPtr, m_Enabled + align, m_Script PPtr):
    reading the whole object would ask the type tree generator for every script (some UI types fail)."""
    import struct
    raw = obj.get_raw_data()
    file_id, path_id = struct.unpack_from("<iq", raw, 16)
    if not path_id:
        return None
    if file_id == 0:
        key = (obj.assets_file.name, path_id)
    else:
        ext = obj.assets_file.externals[file_id - 1].path.rsplit("/", 1)[-1]
        key = (ext, path_id)
    return scripts.get(key) or next((v for (f, pid), v in scripts.items() if pid == path_id and f.endswith(key[0])), None)


def script_index(env):
    """(file, path id) -> (class, namespace, assembly) of every MonoScript."""
    out = {}
    for o in env.objects:
        if o.type.name == "MonoScript":
            d = o.read()
            out[(o.assets_file.name, o.path_id)] = (d.m_ClassName, d.m_Namespace, d.m_AssemblyName)
    return out


def read_script(obj, script):
    cls, ns, asm = script
    asm = asm[:-4] if asm.endswith(".dll") else asm  # the generator names assemblies without the extension
    # UnityPy's get_nodes_up appends ".dll", which the IL2CPP-loaded generator does not know: convert here
    from UnityPy.helpers.TypeTreeHelper import TypeTreeNode
    raw = generator().get_nodes(asm, f"{ns}.{cls}" if ns else cls)
    nodes = TypeTreeNode.from_list([TypeTreeNode(n.m_Level, n.m_Type, n.m_Name, 0, 0, m_MetaFlag=n.m_MetaFlag) for n in raw])
    return obj.read_typetree(nodes)


def resolve(env, v, depth=0):
    """PPtrs -> "<Type> <name>" (one level), lists / dicts recursively."""
    if isinstance(v, dict):
        if set(v) == {"m_FileID", "m_PathID"}:
            if not v["m_PathID"]:
                return None
            return v  # resolved by the caller when the object is reachable
        return {k: resolve(env, x, depth + 1) for k, x in v.items()}
    if isinstance(v, list):
        return [resolve(env, x, depth + 1) for x in v]
    return v


def values(scripts, files=()):
    env = load(*files)
    out = {s: [] for s in scripts}
    by_id = {}
    for o in env.objects:
        by_id[(o.assets_file.name, o.path_id)] = o
    scripts = script_index(env)
    for o in env.objects:
        if o.type.name != "MonoBehaviour":
            continue
        script = script_of(o, scripts)
        name = script[0] if script else None
        if name not in out:
            continue
        tree = read_script(o, script)

        def ref(v):
            if isinstance(v, dict) and set(v) == {"m_FileID", "m_PathID"} and v["m_PathID"]:
                target = None
                if v["m_FileID"] == 0:
                    target = by_id.get((o.assets_file.name, v["m_PathID"]))
                else:
                    try:
                        ext = o.assets_file.externals[v["m_FileID"] - 1].path.rsplit("/", 1)[-1]
                        target = next((x for (f, pid), x in by_id.items() if pid == v["m_PathID"] and f.endswith(ext)), None)
                    except Exception:  # noqa: BLE001
                        target = None
                if target is None:
                    return f"<ref {v['m_FileID']}:{v['m_PathID']}>"
                try:
                    return f"{target.type.name} {target.peek_name() or ''}".strip()
                except Exception:  # noqa: BLE001
                    return target.type.name
            if isinstance(v, dict):
                return {k: ref(x) for k, x in v.items()}
            if isinstance(v, list):
                return [ref(x) for x in v]
            return v
        go = None
        try:
            g = tree.get("m_GameObject") or {}
            go = by_id[(o.assets_file.name, g["m_PathID"])].peek_name()
        except Exception:  # noqa: BLE001
            pass
        out[name].append({"file": o.assets_file.name, "gameObject": go, **{k: ref(v) for k, v in tree.items() if k not in ("m_Script", "m_GameObject")}})
    return out


if __name__ == "__main__":
    if sys.argv[1] == "values":
        res = values(sys.argv[2:])
        OUT.mkdir(parents=True, exist_ok=True)
        path = OUT / "recon" / f"values_{'_'.join(sys.argv[2:])[:80]}.json"
        path.write_text(json.dumps(res, indent=1, default=str))
        print(path, {k: len(v) for k, v in res.items()})
