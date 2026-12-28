"""Read-only access to the user's Risk of Rain 2 Unity data (UnityPy over the Addressables bundles).

    env = load("lemurian")                      # ror2-*-lemurian_* bundles + shared MonoScripts
    body = find_prefab(env, "LemurianBody")     # GameObject by name (prefab roots)
    for go, depth in walk(body): ...

MonoBehaviour fields come from bundle typetrees (needs calmwater_monoscripts_*.bundle). Never writes to the install.
"""
import glob
import os
from pathlib import Path

import numpy as np
import UnityPy

ROR2 = Path(os.environ.get("ROR2_DIR", r"C:\Program Files (x86)\Steam\steamapps\common\Risk of Rain 2"))
AA = ROR2 / "Risk of Rain 2_Data/StreamingAssets/aa/StandaloneWindows64"
MANAGED = ROR2 / "Risk of Rain 2_Data/Managed"


def bundles(*names):
    """ror2-<dlc>-<name>_*.bundle for each name (exact name segment, e.g. 'lemurian' not 'lemurianbruiser')."""
    out = []
    for name in names:
        hits = [p for p in glob.glob(str(AA / "ror2-*.bundle")) if Path(p).name.split("_")[0].split("-", 2)[-1] == name]
        if not hits:
            raise FileNotFoundError(f"no RoR2 bundle for '{name}'")
        out += hits
    return sorted(set(out))


def load(*names, extra=()):
    files = bundles(*names) + [str(p) for p in extra] + glob.glob(str(AA / "calmwater_monoscripts_*.bundle"))
    env = UnityPy.load(*files)
    env.ror2_names = names
    return env


def objects(env, type_name):
    return [o for o in env.objects if o.type.name == type_name]


def script_name(mono):
    try:
        return mono.m_Script.read().m_ClassName
    except Exception:
        return None


def components(go):
    out = []
    for c in go.m_Component:
        ptr = c.component if hasattr(c, "component") else c
        try:
            obj = ptr.deref() if hasattr(ptr, "deref") else None
        except Exception:
            obj = None
        out.append(ptr)
    return out


def component(go, type_name, script=None):
    for ptr in components(go):
        try:
            reader = ptr.deref()
        except Exception:
            continue
        if reader.type.name != type_name:
            continue
        if script is None:
            return reader
        if script_name(reader.read()) == script:
            return reader
    return None


def scripts(go):
    """{script class name: typetree dict} for every MonoBehaviour on a GameObject (first of each class)."""
    out = {}
    for ptr in components(go):
        try:
            reader = ptr.deref()
        except Exception:
            continue
        if reader.type.name != "MonoBehaviour":
            continue
        name = script_name(reader.read())
        if name and name not in out:
            out[name] = reader.read_typetree()
    return out


def find_prefab(env, name):
    for o in objects(env, "GameObject"):
        if o.peek_name() == name:
            go = o.read()
            t = go.m_Transform.read() if hasattr(go, "m_Transform") else component(go, "Transform").read()
            if t.m_Father.m_PathID == 0:
                return go
    raise KeyError(f"prefab {name} not found")


def transform(go):
    return component(go, "Transform").read()


def children(go):
    return [c.read().m_GameObject.read() for c in transform(go).m_Children]


def walk(go, depth=0):
    yield go, depth
    for c in children(go):
        yield from walk(c, depth + 1)


def path_of(go, root):
    names = []
    t = transform(go)
    while True:
        names.append(t.m_GameObject.read().m_Name)
        if t.m_GameObject.path_id == root.object_reader.path_id or t.m_Father.m_PathID == 0:
            break
        t = t.m_Father.read()
    return "/".join(reversed(names[:-1])) if names[-1] == root.m_Name else "/".join(reversed(names))


# ---- transform math (Unity: left-handed, Y up; quaternions x,y,z,w) ----

def quat_to_mat(q):
    x, y, z, w = q
    return np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
                     [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
                     [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]])


def mat_to_quat(m):
    t = np.trace(m)
    if t > 0:
        s = np.sqrt(t + 1.0) * 2
        q = [(m[2, 1] - m[1, 2]) / s, (m[0, 2] - m[2, 0]) / s, (m[1, 0] - m[0, 1]) / s, 0.25 * s]
    elif m[0, 0] > m[1, 1] and m[0, 0] > m[2, 2]:
        s = np.sqrt(1.0 + m[0, 0] - m[1, 1] - m[2, 2]) * 2
        q = [0.25 * s, (m[0, 1] + m[1, 0]) / s, (m[0, 2] + m[2, 0]) / s, (m[2, 1] - m[1, 2]) / s]
    elif m[1, 1] > m[2, 2]:
        s = np.sqrt(1.0 + m[1, 1] - m[0, 0] - m[2, 2]) * 2
        q = [(m[0, 1] + m[1, 0]) / s, 0.25 * s, (m[1, 2] + m[2, 1]) / s, (m[0, 2] - m[2, 0]) / s]
    else:
        s = np.sqrt(1.0 + m[2, 2] - m[0, 0] - m[1, 1]) * 2
        q = [(m[0, 2] + m[2, 0]) / s, (m[1, 2] + m[2, 1]) / s, 0.25 * s, (m[1, 0] - m[0, 1]) / s]
    q = np.array(q)
    return q / np.linalg.norm(q)


def trs(t, q, s):
    m = np.eye(4)
    m[:3, :3] = quat_to_mat(q) * np.asarray(s)[None, :]
    m[:3, 3] = t
    return m


def decompose(m):
    t = m[:3, 3].copy()
    a = m[:3, :3]
    s = np.linalg.norm(a, axis=0)
    if np.linalg.det(a) < 0:
        s[0] = -s[0]
    r = a / s[None, :]
    return t, mat_to_quat(r), s


def local_trs(tr):
    p, q, s = tr.m_LocalPosition, tr.m_LocalRotation, tr.m_LocalScale
    return (p.x, p.y, p.z), (q.x, q.y, q.z, q.w), (s.x, s.y, s.z)


def local_matrix(tr):
    return trs(*local_trs(tr))


def world_matrix(go, stop=None):
    """Matrix of go relative to the ancestor 'stop' (or the prefab root)."""
    m = np.eye(4)
    t = transform(go)
    while True:
        if stop is not None and t.m_GameObject.path_id == stop.object_reader.path_id:
            break
        m = local_matrix(t) @ m
        if t.m_Father.m_PathID == 0:
            break
        t = t.m_Father.read()
    return m


def unity_matrix(mx):
    """UnityPy Matrix4x4f (column-major e<row><col>) -> numpy 4x4."""
    return np.array([[getattr(mx, f"e{r}{c}") for c in range(4)] for r in range(4)])
