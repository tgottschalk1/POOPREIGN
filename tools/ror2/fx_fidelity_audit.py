"""Static effect-fidelity audit: which converter approximations hit the RoR2 effects each character actually uses.

Reads extracted/ror2/<key>/vfx/fx_ir.json (unity_fx.py IR) and bosses/RiskOfRain2/<Folder>/ror2.json (which effects a
skill, projectile, death or spawn references). For every used effect it lists the IR parts the native FXR build drops or
approximates (tools/fx/fxr_build.mjs): skipped materials (distortion), meshes baked as a sphere / chunk sprite, particle
noise (random turns) and particle trails (streaks) - approximations, textures at the 256 px bake cap, Cloud Remap ramps. Output:
logs/ror2_fx_audit.json plus a summary table on stdout.

usage: fx_fidelity_audit.py [key ...]
"""
import json
import sys
from collections import Counter
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
EXT = REPO / "extracted" / "ror2"


def folders():
    out = {}
    for p in (REPO / "bosses" / "RiskOfRain2").glob("*/boss.json"):
        b = json.loads(p.read_text(encoding="utf-8"))
        out[b["id"].split(".", 1)[1]] = p.parent
    return out


def walk(node, path, issues):
    path = f"{path}/{node['name']}"
    p = node.get("particles")
    parts = [("particles", p)] + [(k, node.get(k)) for k in ("line", "trail", "mesh")]
    for kind, part in parts:
        if not part:
            continue
        m = part.get("material") or {}
        if m.get("skip"):
            issues.append((path, kind, "skipped: " + m["skip"]))
            continue
        if m.get("mesh_shape") in ("sphere", "chunk") and (kind == "mesh" or (p and p["render"]["mode"] == "mesh")):
            issues.append((path, kind, f"mesh baked as {m['mesh_shape']} sprite {m.get('mesh_size')}"))
        if m.get("src_size") and max(m["src_size"]) > max(m.get("size") or [0]) and not m.get("mesh_shape"):
            issues.append((path, kind, f"texture downscaled {m['src_size']} -> {m['size']}"))
        if m.get("remap"):
            issues.append((path, kind, "cloud remap ramp"))
    if p:
        if p.get("noise") and max(abs(v) for v in _vals(p["noise"]["strength"])) > 0.01:
            issues.append((path, "particles", f"noise as random turns {p['noise']}"))
        if p.get("trail"):
            issues.append((path, "particles", "particle trail as streak"))
    for c in node.get("children", []):
        walk(c, path, issues)


def _vals(v):
    if "c" in v:
        return [v["c"]]
    if "r" in v:
        return v["r"]
    if "k" in v:
        return [k[1] * v.get("s", 1) for k in v["k"]]
    if "kk" in v:
        return [x * v.get("s", 1) for k in v["kk"] for x in k[1:]]
    return [0]


def main(keys):
    fold = folders()
    report, totals = {}, Counter()
    for key in keys or sorted(fold):
        ir_path = EXT / key / "vfx" / "fx_ir.json"
        if not ir_path.exists() or key not in fold:
            continue
        effects = json.loads(ir_path.read_text(encoding="utf-8"))["effects"]
        refs = (fold[key] / "ror2.json").read_text(encoding="utf-8")
        used = {n: e for n, e in effects.items() if f'"{n}"' in refs}
        per = {}
        for name, e in used.items():
            issues = []
            for n in e["nodes"]:
                walk(n, "", issues)
            per[name] = [{"node": a, "part": b, "issue": c} for a, b, c in issues]
            for _, _, c in issues:
                totals[c.split(" [")[0].split(" {")[0]] += 1
        report[key] = {"effects": len(effects), "used": len(used), "issues": per}
        cnt = Counter(i["issue"].split(" [")[0].split(" {")[0] for v in per.values() for i in v)
        print(f"{key:16s} used {len(used):3d}/{len(effects):3d}  " + ", ".join(f"{k}: {v}" for k, v in sorted(cnt.items())))
    print("TOTAL", dict(totals))
    out = REPO / "logs" / "ror2_fx_audit.json"
    out.write_text(json.dumps(report, indent=1), encoding="utf-8")
    print("wrote", out.relative_to(REPO))


if __name__ == "__main__":
    main(sys.argv[1:])
