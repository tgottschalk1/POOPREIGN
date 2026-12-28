"""Model stage of tools/weapons/er_weapons.py: weapon parts + their private DLC materials.

ER weapon models are /parts/wp_a_<equipModelId:04d>.partsbnd.dcx (+ the _l low-detail copy) with their own TPF.
Their materials are ER-private (P[WP_A_<id>]_*) and live in ER's allmaterial_dlc01/02 bundles, which Nightreign does
not have: they are merged into the shared mod/material/allmaterial.matbinbnd.dcx (tools/merge_materials.py, never a
copy over it). Shaders are checked against Nightreign's shader list; a missing one is an error (repair_shaders.py
would be the fix, losing the special look).
"""
import os
import json
import shutil
from pathlib import Path
import re
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools/eldenring"))
from soulstruct.containers import Binder  # noqa: E402

TOOL = ROOT / "tools/NrTool/bin/out/NrTool.exe"
NR_SHADERS = ROOT / "extracted/nightreign/shader/names.txt"
DONOR = "/parts/wp_a_0200.partsbnd.dcx"  # native NR weapon: FLVER header + vertex stream layouts
ER_BUNDLES = ["/material/allmaterial.matbinbnd.dcx", "/material/allmaterial_dlc01.matbinbnd.dcx",
              "/material/allmaterial_dlc02.matbinbnd.dcx"]


def leaf(p):
    return p.replace("\\", "/").rsplit("/", 1)[-1]


def flver_materials(partsbnd, work):
    """Material names of EVERY FLVER in the binder (flver-info on a binder reads only the first one; the _1 / _L
    meshes use their own materials, e.g. P[WP_A_0638]_Metal_L)."""
    names = set()
    for e in Binder.from_path(partsbnd).entries:
        if not e.name.lower().endswith(".flver"):
            continue
        tmp = work / "flver" / leaf(e.name)
        tmp.parent.mkdir(exist_ok=True)
        tmp.write_bytes(e.get_uncompressed_data())
        out = subprocess.run([str(TOOL), "flver-info", str(tmp)], capture_output=True, text=True, cwd=ROOT).stdout
        names |= {Path(m.replace("\\", "/")).stem for m in re.findall(r"mtd '([^']*)'", out)}
    return names


def stage(work, weapons, src, report):
    nr_live = ROOT / "mod/material/allmaterial.matbinbnd.dcx"
    live = {leaf(e.path).lower() for e in Binder.from_path(nr_live).entries}
    shaders = {n.strip().lower().rsplit(".", 1)[0] for n in NR_SHADERS.read_text().split()}
    staged, wanted, models = {}, set(), {}
    for w in weapons:
        model = w["_er"]["equipModelId"]
        files = []
        for suffix in ("", "_l"):
            path = f"/parts/wp_a_{model:04d}{suffix}.partsbnd.dcx"
            if src.has("NR", path):
                raise RuntimeError(f"Nightreign already has {path}; relocate the model id")
            if not src.has("ER", path):
                continue
            local = src.get("ER", path)
            # ER weapon FLVERs (0x2001A, interleaved buffers) draw nothing as NR parts: rebuild them on NR's own
            # wp_a_0200 (0x20021 single-attribute streams). Verified in game 2026-11-28 (docs/WEAPON_IMPORT.md).
            converted = work / "parts" / leaf(path)
            converted.parent.mkdir(exist_ok=True)
            out = subprocess.run([str(TOOL), "parts-nr", str(local), str(src.get("NR", DONOR)), str(converted)],
                                 capture_output=True, text=True, cwd=ROOT)
            if out.returncode:
                raise RuntimeError(f"parts-nr {path}: {(out.stdout + out.stderr)[-1500:]}")
            staged["parts/" + leaf(path)] = converted
            files.append(leaf(path))
            wanted |= flver_materials(local, work)
        models[w["key"]] = {"model": model, "files": files}
    # private materials: from ER's bundles, those the live bundle lacks
    bundle = None
    found = {}
    for path in ER_BUNDLES:
        b = Binder.from_path(src.get("ER", path))
        for e in b.entries:
            stem = Path(leaf(e.path)).stem
            if stem in wanted and stem not in found:
                found[stem] = e
                if bundle is None:
                    bundle = b
    missing = sorted(m for m in wanted if m not in found and (m + ".matbin").lower() not in live)
    if missing:
        raise RuntimeError(f"materials not found in ER or Nightreign: {missing}")
    add = {k: e for k, e in found.items() if (k + ".matbin").lower() not in live}
    bad = []
    for stem, e in add.items():
        data = e.get_uncompressed_data()
        spx = re.findall(rb"([A-Za-z0-9_\[\]]+)\.spx", data.replace(b"\x00", b""))
        if spx and spx[-1].decode().lower() not in shaders:
            bad.append((stem, spx[-1].decode()))
    # materials on ELDEN RING-only shaders (crystal / sun / blend variants Nightreign never compiled) draw nothing:
    # they are rewritten below onto Nightreign's own weapon material (tools/eldenring/repair_shaders.py does the same
    # for boss materials), fed with the weapon's own albedo / normal / metallic; the special shading is lost
    report["materials_remapped"] = [stem for stem, _ in bad]
    if add:
        out = Binder.from_path(src.get("ER", ER_BUNDLES[1]))
        for e in list(out.entries):
            out.remove_entry(e)
        for i, (stem, e) in enumerate(sorted(add.items())):
            new = e.copy() if hasattr(e, "copy") else e
            new.entry_id = i
            out.add_entry(new)
        target = work / "weapon_materials.matbinbnd"
        out.write(target)
        bundle_path = target.with_suffix(target.suffix + ".dcx") if not target.exists() else target
        if bad:
            bundle_path = remap_materials(work, bundle_path, [stem for stem, _ in bad])
        report.setdefault("materials_bundle", str(bundle_path))
    report["models"] = {"weapons": models, "materials_added": sorted(add), "materials_native": sorted(wanted - set(add))}
    import weapon_mhw  # MHW Great Sword parts (converted by tools/weapons/mhw_weapon_model.py)
    staged.update(weapon_mhw.all_parts())
    staged.update(body_dummies(work, src, report))
    print(f"models: {sum(len(m['files']) for m in models.values())} parts files, {len(add)} private materials to merge")
    return staged

REMAP_TEMPLATE = "P[WP_A_0600]_Metal"  # Nightreign's greatsword material (C[DetailBlend]): albedo 7, normal 0, metallic 3
REMAP_SLOTS = {"AlbedoMap": "C_DetailBlend__snp_Texture2D_7_AlbedoMap", "NormalMap": "C_DetailBlend__snp_Texture2D_0_NormalMap",
               "MetallicMap": "C_DetailBlend__snp_Texture2D_3_MetallicMap"}


def remap_materials(work, bundle, stems):
    """Rewrite the named materials of the staged weapon bundle onto REMAP_TEMPLATE (NrTool matbin-remap)."""
    env = {**os.environ, "MSYS_NO_PATHCONV": "1", "NR_MATBIN_ARCHIVE": str(bundle)}
    remaps = []
    for stem in stems:
        dump = subprocess.run([str(TOOL), "matbin", stem], capture_output=True, text=True, env=env, cwd=ROOT,
                              encoding="utf-8", errors="replace").stdout
        samplers = {}
        for kind, slot in REMAP_SLOTS.items():
            m = next((m for m in re.finditer(r"sampler \S*_" + kind + r"\S* = (\S+\.tif)", dump)
                      if not m.group(1).upper().startswith("AAT")), None)
            if m:
                samplers[slot] = m.group(1)
        if REMAP_SLOTS["AlbedoMap"] not in samplers:
            raise RuntimeError(f"{stem}: no albedo texture to remap with")
        remaps.append({"name": stem, "template": REMAP_TEMPLATE, "samplers": samplers})
    out = work / "weapon_materials_remapped.matbinbnd.dcx"
    plan = work / "material_remap.json"
    plan.write_text(json.dumps({"archive": str(bundle), "out": str(out), "keep": ["AAT"], "remaps": remaps}, indent=1))
    r = subprocess.run([str(TOOL), "matbin-remap", str(plan)], capture_output=True, text=True, cwd=ROOT)
    if r.returncode:
        raise RuntimeError(f"matbin-remap: {(r.stdout + r.stderr)[-1500:]}")
    print(f"materials: {len(remaps)} remapped onto {REMAP_TEMPLATE}")
    return out


def body_dummies(work, src, report):
    """ELDEN RING's player body has weapon dummy polys Nightreign's lacks (DLC points 421-429, 710/711, ...): a
    WepAbsorpPosParam row pointing at one draws nothing (Backhand Blade / Smithscript Cirque showed one blade in both
    hands: their left blade sits at 426, the reversed left-hand grip). They are copied into Nightreign's c0000 body
    (NrTool flver-dummies "import": attach / parent nodes mapped by name; points whose parent node only ELDEN RING has
    are skipped) -> mod/chr/c0000.chrbnd.dcx (a copy of Nightreign's, only dummies added)."""
    import subprocess
    nr, er = src.get("NR", "/chr/c0000.chrbnd.dcx"), src.get("ER", "/chr/c0000.chrbnd.dcx")

    def ids(path):
        out = subprocess.run([str(TOOL), "flver-info", str(path)], capture_output=True, text=True, cwd=ROOT).stdout
        return {int(m) for m in re.findall(r"^  dummy (\d+):", out, re.M)}

    missing = sorted(ids(er) - ids(nr))
    target = work / "c0000.chrbnd.dcx"
    shutil.copy2(nr, target)
    plan = work / "body_dummies.json"
    plan.write_text(json.dumps({"import": {"from": str(er), "ids": missing}}))
    r = subprocess.run([str(TOOL), "flver-dummies", str(target), str(plan)], capture_output=True, text=True, cwd=ROOT)
    if r.returncode:
        raise RuntimeError(f"flver-dummies: {(r.stdout + r.stderr)[-1500:]}")
    added = sorted(int(m) for m in re.findall(r"dummy (\d+) imported", r.stdout))
    report["body_dummies"] = {"added": added, "skipped": sorted(set(missing) - set(added))}
    print(f"body: {len(added)} ELDEN RING weapon dummies added to c0000")
    return {"chr/c0000.chrbnd.dcx": target}
