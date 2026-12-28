"""Make ER boss materials whose shader Nightreign lacks render, on a native Nightreign character shader.

Owner test 2026-10-22: Placidusax fully invisible, Elden Beast only its sword, Putrescent Knight only its weapon,
Radagon without hair, Midra without head, Fire Giant without eye, Messmer's spear and Miquella missing. Every one of
those meshes uses a boss-specific ELDEN RING shader (C[c4520]_Dragon, C[c2200]_Body, C[c5020]_Oil, ...) that is not in
Nightreign's shaderbdle; a material whose shader is missing draws nothing. Nightreign recompiled all shader bundles
(different permutations, _cloth bundles reduced to a metaparam), so the source bundles cannot be added.

For each private material of an installed ER model (C[c87xx]..C[c89xx]) whose shader is missing, the material is
rewritten (NrTool matbin-remap) from a vanilla Nightreign template material - C[AMSN] (albedo / metallic / normal),
C[AMSN]_Glow when the source has an emissive texture, C[Fur] for hair - each in its _cloth form for cloth meshes, fed
with the source material's own character textures (the stem with albedo + normal + metallic in the model's TPF).
The special look (glow, crystal, oil, rune animation) is lost; the mesh and its real textures render. FLVERs, other
materials and textures are untouched. Ownership journals are checked and updated like repair_materials.py.

    tools/.venv/Scripts/python.exe tools/eldenring/repair_shaders.py [--install]
"""
import argparse
from datetime import datetime
import glob
import json
import os
from pathlib import Path, PureWindowsPath
import re
import shutil
import subprocess

from install_bosslab import closed
from repair_binder_layout import atomic, sha

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "extracted/eldenring/integration"
TOOL = ROOT / "tools/NrTool/bin/out/NrTool.exe"
MATERIAL = "mod/material/allmaterial.matbinbnd.dcx"
NR_SHADERS = ROOT / "extracted/nightreign/shader/names.txt"
TEMPLATES = {("amsn", False): "C[c2040]_Candle", ("amsn", True): "C[c2041]_Fur2_Cloth",
             ("glow", False): "C[c2030]_Egg_Emissive", ("glow", True): "C[c2041]_Fur2_Cloth",
             ("fur", False): "C[c2010]_HD_Hair", ("fur", True): "C[c2010]_HD_Hair_Cloth"}
SLOTS = {"albedo": r"_2_AlbedoMap_0$|_8_AlbedoMap$", "metallic": r"_0_MetallicMap_0$", "normal": r"_7_NormalMap_4$|_0_NormalMap$",
         "emissive": r"EmissiveMap$"}
# Models whose vertex-animation materials ([VA_Loop] / [VA_Morph]) explode in Nightreign: drawn static on C[AMSN]
# (Rykard / God-Devouring Serpent: screen-filling stretched flesh, 2026-10-22 owner + agent test).
VA_STATIC = {"c8810"}
AVOID = ("tile", "1m", "test", "mask", "detail", "dirt", "noise", "crack", "3m")


def tool(*args, archive=None):
    env = {**os.environ, "MSYS_NO_PATHCONV": "1"}
    env.pop("NR_MATBIN_ARCHIVE", None)
    if archive:
        env["NR_MATBIN_ARCHIVE"] = str(archive)
    r = subprocess.run([str(TOOL), *map(str, args)], capture_output=True, text=True, env=env)
    if r.returncode:
        raise RuntimeError(f"NrTool {args[0]}: {(r.stdout + r.stderr)[-800:]}")
    return r.stdout


def materials(dump):
    """NrTool matbin output -> {stem: {"shader": stem, "samplers": [(type, path)]}}"""
    out, cur = {}, None
    for line in dump.splitlines():
        m = re.match(r"== (.+?) \| shader (.+?) \| source", line)
        if m:
            cur = out.setdefault(PureWindowsPath(m[1]).stem, {"shader": PureWindowsPath(m[2]).stem, "samplers": []})
            continue
        m = re.match(r"\s+sampler (\S+) = (.*?) \| Key", line)
        if m and cur is not None:
            cur["samplers"].append((m[1], m[2].strip()))
    return out


def material_info(names, archive=None):
    """matbin dump of exact material names; NrTool matches substrings and prints at most 40, so query a few at a time"""
    out = {}
    names = sorted(set(names))
    for i in range(0, len(names), 6):
        found = materials(tool("matbin", *names[i:i + 6], archive=archive))
        out.update({k: v for k, v in found.items() if k in names})
    return out


def textures(model):
    return {m[1].lower() for m in re.finditer(r"^\s+(\S+)\s+format", tool("tpf-info", ROOT / f"mod/chr/{model}_h.texbnd.dcx"), re.M)}


def plan_material(name, info, available, template_slots):
    shader = info["shader"]
    cloth = shader.lower().endswith("_cloth")
    paths = [p for _, p in info["samplers"] if p]
    chr_paths = [p for p in paths if "\\chr\\" in p.lower() and PureWindowsPath(p).stem.lower() in available]
    stems = {}
    for p in chr_paths:
        stem = PureWindowsPath(p).stem
        base, _, suffix = stem.rpartition("_")
        stems.setdefault(base.lower(), {})[suffix.lower()] = p

    def score(item):
        base, kinds = item
        return (("a" in kinds) * 4 + ("n" in kinds) * 2 + ("m" in kinds) - 3 * any(w in base for w in AVOID))
    best = max(stems.items(), key=score)[1] if stems else {}
    albedo = best.get("a") or next((p for t, p in info["samplers"] if "Albedo" in t and p), "")
    if not albedo:
        return None  # texture-less effect meshes (Radagon's smoke shells) would draw as solid untextured shells
    emissive = best.get("em") or next((p for t, p in info["samplers"] if "Emissive" in t and p), "")
    kind = "fur" if re.search(r"hair|fur", shader, re.I) and "[VA_" not in shader else "glow" if emissive else "amsn"
    template = TEMPLATES[(kind, cloth)]
    slots = template_slots[template]
    want = {"albedo": albedo, "metallic": best.get("m", ""), "normal": best.get("n", ""), "emissive": emissive}
    samplers = {}
    for role, path in want.items():
        slot = next((t for t in slots if re.search(SLOTS[role], t)), None)
        if slot and path:
            samplers[slot] = path
    return {"name": name, "source_shader": shader, "template": template, "kind": kind, "cloth": cloth, "samplers": samplers}


def main(install=False):
    if install:
        closed()
    nr_shaders = {n.rsplit(".", 1)[0].lower() for n in NR_SHADERS.read_text().split()}
    models = sorted({json.load(open(p, encoding="utf-8"))["spawn"]["model"] for p in glob.glob(str(ROOT / "bosses/EldenRing/*/boss.json"))})
    template_slots = {t: [s for s, _ in info["samplers"]] for t, info in material_info(TEMPLATES.values()).items()}
    missing = set(TEMPLATES.values()) - set(template_slots)
    if missing:
        raise RuntimeError(f"vanilla templates not found: {missing}")
    remaps, report = [], {}
    for model in models:
        names = sorted({PureWindowsPath(m).stem for m in re.findall(r"mtd '([^']*)'", tool("flver-info", ROOT / f"mod/chr/{model}.chrbnd.dcx"))})
        private = [n for n in names if re.match(r"C\[c8[7-9]\d\d\]", n)]
        if not private:
            continue
        available = textures(model)
        rows = []
        for name, info in material_info(private, archive=ROOT / MATERIAL).items():
            if info["shader"].lower() in nr_shaders and not (model in VA_STATIC and "[va_" in info["shader"].lower()):
                continue
            row = plan_material(name, info, available, template_slots)
            if row is None:
                print(f"  {name}: no source albedo - left as is")
                continue
            remaps.append(row)
            rows.append(row)
        if rows:
            report[model] = rows
            print(f"{model}: {len(rows)} materials -> " + ", ".join(f"{r['name']}({r['source_shader']}->{r['kind']}{', cloth' if r['cloth'] else ''})" for r in rows)[:400])
    work = OUT / ("shaders-" + datetime.now().strftime("%Y%m%d-%H%M%S"))
    work.mkdir(parents=True)
    staged = work / "allmaterial.matbinbnd.dcx"
    plan = {"archive": str(ROOT / MATERIAL), "out": str(staged), "keep": ["AAT"], "remaps": remaps}
    (work / "plan.json").write_text(json.dumps(plan, indent=1), encoding="utf-8")
    print(tool("matbin-remap", work / "plan.json").strip())
    # every remapped material must now name a shader Nightreign has
    after = material_info([r["name"] for r in remaps], archive=staged)
    bad = [n for n, i in after.items() if i["shader"].lower() not in nr_shaders]
    if bad or len(after) < len(remaps):
        raise RuntimeError(f"remap check failed: {bad} / {len(after)} of {len(remaps)}")
    receipt = {"state": "staged", "materials": len(remaps), "models": report, "archive": MATERIAL, "staged": str(staged.relative_to(ROOT))}
    if install:
        closed()
        partial_path, lab_path, assets_path = (OUT / n for n in ("installed_partial.json", "bosslab_install.json", "assets.json"))
        partial, lab, assets = (json.loads(p.read_text(encoding="utf-8")) for p in (partial_path, lab_path, assets_path))
        owned = dict(partial["files"])
        owned.update({n: row["installed"] for n, row in lab["files"].items()})
        target = ROOT / MATERIAL
        if sha(target.read_bytes()) != owned.get(MATERIAL):
            raise RuntimeError("Unowned/concurrently changed material archive")
        for p in (partial_path, lab_path, assets_path, target):
            shutil.copy2(p, work / ("previous_" + p.name))
        raw = staged.read_bytes()
        atomic(target, raw)
        package = OUT / "package" / MATERIAL.removeprefix("mod/")
        if package.exists() and sha(package.read_bytes()) == owned[MATERIAL]:
            atomic(package, raw)  # the staged package keeps the repair for later reinstalls
        digest = sha(raw)
        if MATERIAL in partial["files"]:
            partial["files"][MATERIAL] = digest
        if MATERIAL in lab["files"]:
            lab["files"][MATERIAL]["installed"] = digest
        for row in assets["files"]:
            if row["destination"] == MATERIAL.removeprefix("mod/"):
                row["sha256"] = digest
        for p, data in ((partial_path, partial), (lab_path, lab), (assets_path, assets)):
            atomic(p, (json.dumps(data, indent=2) + "\n").encode())
        receipt.update(state="installed_rendering_unverified", before=owned[MATERIAL], after=digest)
    (work / "receipt.json").write_text(json.dumps(receipt, indent=1), encoding="utf-8")
    (ROOT / "extracted/eldenring/full_repair").mkdir(parents=True, exist_ok=True)
    (ROOT / "extracted/eldenring/full_repair/shader_repair.json").write_text(json.dumps(receipt, indent=1), encoding="utf-8")
    print(f"{receipt['state']}: {len(remaps)} materials on {len(report)} models; plan {work / 'plan.json'}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--install", action="store_true")
    main(parser.parse_args().install)
