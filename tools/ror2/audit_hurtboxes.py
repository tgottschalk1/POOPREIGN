"""The source's hurt boxes (collider type, bone, size, weak point) of every RoR2 body against the capsules our models carry.
Reads the owner's installed bundles, writes nothing.
    tools/.venv/Scripts/python.exe tools/ror2/audit_hurtboxes.py [key...]
Sizes are metres at the shipped body scale."""
import json
import sys
from pathlib import Path

import numpy as np

import ror2_unity as u

ROOT = Path(__file__).resolve().parents[2]


def scripts_named(go, name):
    for p in u.components(go):
        r = p.deref() if hasattr(p, "deref") else p
        if r.type.name == "MonoBehaviour":
            try:
                if u.script_name(r.read()) == name:
                    yield r
            except Exception:
                continue


def collider(go):
    for p in u.components(go):
        r = p.deref() if hasattr(p, "deref") else p
        if r.type.name in ("CapsuleCollider", "SphereCollider", "BoxCollider"):
            return r.type.name, r.read_typetree()
    return None, None


def vec(v):
    return np.array([v["x"], v["y"], v["z"]], float)


def boxes(key, cfg):
    env = u.load(*cfg["bundles"])
    body = u.find_prefab(env, cfg["body"])
    unit = json.loads((ROOT / "extracted/ror2" / key / "model.json").read_text(encoding="utf-8"))["nr_scale"]
    out = []
    for go, _ in u.walk(body):
        for hb in scripts_named(go, "HurtBox"):
            t = hb.read_typetree()
            kind, c = collider(go)
            if not kind:
                continue
            scale = np.linalg.norm(np.array(u.world_matrix(go, body))[:3, :3], axis=0) * unit
            if kind == "BoxCollider":
                size = vec(c["m_Size"]) * scale
            elif kind == "SphereCollider":
                size = np.full(3, 2 * c["m_Radius"] * scale.max())
            else:
                axis = c["m_Direction"]
                size = np.full(3, 2 * c["m_Radius"] * max(scale[i] for i in range(3) if i != axis))
                size[axis] = max(size[axis], c["m_Height"] * scale[axis])
            parent = u.path_of(go, body).split("/")
            out.append({"name": go.m_Name, "bone": parent[-2] if len(parent) > 1 else "", "kind": kind[:-8], "size": size.round(2).tolist(),
                        "weak": bool(t.get("isSniperTarget")), "bullseye": bool(t.get("isBullseye")), "modifier": t.get("damageModifier", 0)})
    return out


def main(keys):
    roster = json.loads((ROOT / "data/ror2_roster.json").read_text(encoding="utf-8"))["models"]
    for key in keys or roster:
        try:
            found = boxes(key, roster[key])
        except Exception as e:
            print(f"## {key}: {type(e).__name__}: {e}")
            continue
        weak = [b for b in found if b["weak"]]
        print(f"## {key}: {len(found)} hurt boxes, weak points {[b['bone'] for b in weak]}")
        for b in found:
            print(f"   {b['bone'][:22]:22} {b['kind']:8} {b['size']} {'WEAK' if b['weak'] else ''} {'modifier ' + str(b['modifier']) if b['modifier'] else ''}")


if __name__ == "__main__":
    main(sys.argv[1:])
