"""Read-only DS2 installed/staged render audit. Output stays under extracted/ds2/."""
import hashlib
import re
from pathlib import Path

from ds2_common import ENV, OUT, ROOT, nrtool, read_json, write_json


def leaf(path):
    return path.replace("\\", "/").rsplit("/", 1)[-1].lower()


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest() if path.exists() else None


def main():
    material_path = ROOT / "mod/material/allmaterial.matbinbnd.dcx"
    materials = {leaf(m) for m in re.findall(r"\s(\S+\.matbin)\s+->", nrtool("inspect", material_path).stdout)}
    ENV["NR_MATBIN_ARCHIVE"] = str(material_path)
    shader_names = {leaf(n).rsplit(".", 1)[0] for n in
                    (ROOT / "extracted/nightreign/shader/names.txt").read_text(encoding="utf-8").split()}
    shader_info = {}
    rows = []
    for cfg in read_json(ROOT / "data/ds2_roster.json")["models"]:
        dst = cfg["dst"]
        builds = sorted(p for p in (OUT / "build").glob(f"{dst}-*")
                        if (p / "package/chr" / f"{dst}.chrbnd.dcx").exists())
        live = ROOT / "mod/chr" / f"{dst}.chrbnd.dcx"
        if not live.exists():
            continue
        info = nrtool("flver-info", live).stdout
        refs = sorted(set(re.findall(r"mtd '([^']+)'", info)))
        missing = [m for m in refs if leaf(m).removesuffix(".mtd") + ".matbin" not in materials]
        for ref in refs:
            name = leaf(ref).removesuffix(".mtd") + ".matbin"
            if name not in shader_info:
                dump = nrtool("matbin", name).stdout
                shaders = re.findall(r"^== (.+?) \| shader (.+?) \| source", dump, re.M)
                shader_info[name] = [leaf(s).rsplit(".", 1)[0] for m, s in shaders if leaf(m) == name]
        missing_shaders = {m: shader_info[leaf(m).removesuffix(".mtd") + ".matbin"] for m in refs
                           if not shader_info[leaf(m).removesuffix(".mtd") + ".matbin"] or
                           any(s not in shader_names for s in shader_info[leaf(m).removesuffix(".mtd") + ".matbin"])}
        texture_info = nrtool("tpf-info", ROOT / "mod/chr" / f"{dst}_h.texbnd.dcx").stdout
        textures = {m.lower() for m in re.findall(r"^\s+(\S+)\s+format", texture_info, re.M)}
        texture_refs = {leaf(p).removesuffix(".tif").removesuffix(".dds")
                        for p in re.findall(r"^\s+tex \S+ = (.+)$", info, re.M)}
        missing_textures = sorted(texture_refs - textures)
        evidence = OUT / "owner_test_20261208/installed" / dst
        evidence.mkdir(parents=True, exist_ok=True)
        nrtool("binder-get", ROOT / "mod/chr" / f"{dst}.anibnd.dcx", 4000000, evidence / "skeleton.hkx")
        nrtool("skeleton-export", evidence / "skeleton.hkx", evidence / "skeleton.json")
        nrtool("flver-mesh-dump", live, evidence / "mesh.json")
        skeleton, mesh = read_json(evidence / "skeleton.json"), read_json(evidence / "mesh.json")
        rig_names = {b["name"] for b in skeleton["bones"]}
        missing_nodes = sorted({mesh["nodes"][i] for row, weights in zip(mesh["bones"], mesh["weights"])
                                for i, w in zip(row, weights) if w > 0 and mesh["nodes"][i] not in rig_names})
        affected = sum(any(w > 0 and mesh["nodes"][i] not in rig_names for i, w in zip(row, weights))
                       for row, weights in zip(mesh["bones"], mesh["weights"]))
        work = builds[-1] if builds else None
        staged = work / "package/chr" / live.name if work else None
        staged_info = nrtool("flver-info", staged).stdout if staged else ""
        # Death mist adds dummies to installed files; compare the model's render portion separately.
        render = lambda s: s.split("  bones:")[0].splitlines()[1:]
        report = read_json(work / "build_report.json") if work and (work / "build_report.json").exists() else {}
        row = dict(source=cfg["chr"], dst=dst, key=cfg["key"], materials=refs, missing_materials=missing,
                   missing_shaders=missing_shaders, missing_textures=missing_textures,
                   unanimated_weighted_nodes=missing_nodes, affected_vertices=affected, vertices=len(mesh["positions"]),
                   build=str(work.relative_to(ROOT)) if work else None,
                   live_sha256=digest(live), staged_sha256=digest(staged) if staged else None,
                   render_description_matches=render(info) == render(staged_info),
                   skin_check=report.get("skin_check"), wide_bone_indices=report.get("wide_bone_indices"))
        rows.append(row)
        print(dst, cfg["chr"], "missing materials/shaders/textures", len(missing), len(missing_shaders), len(missing_textures),
              "unanimated weighted nodes", len(missing_nodes), "affected vertices", affected, flush=True)
    write_json(OUT / "owner_test_20261208/model_audit.json", dict(material_bundle_sha256=digest(material_path), shaders=shader_info, models=rows))


if __name__ == "__main__":
    main()
