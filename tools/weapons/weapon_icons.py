"""Icon stage of tools/weapons/er_weapons.py: ELDEN RING's own item icons for the imported weapons.

Both games draw an item icon from MENU_Knowledge_<EquipParamWeapon.iconId>.tpf.dcx in a split menu binder
(ER menu/hi|low/00_solo.tpfbhd/bdt -> NR menu/00_solo_h|_l.tpfbhd/bdt). The weapons keep ER's iconId (12260 Dryleaf
Arts, 12279 Rellana's Twin Blades; NR does not use those ids) and the icon textures are copied over (NrTool bxf-add).
"""
import json
from pathlib import Path
import re
import subprocess
import sys

from soulstruct.containers import Binder

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(Path(__file__).parent), str(ROOT / "tools/mhw")]
TOOL = ROOT / "tools/NrTool/bin/out/NrTool.exe"
PAIRS = [("/menu/hi/00_solo", "/menu/00_solo_h"), ("/menu/low/00_solo", "/menu/00_solo_l")]
# Inventory / HUD icons are not MENU_Knowledge: they are MENU_ItemIcon_<id> sub-rectangles of BC7 atlases (layout XML
# in 01_common_*.sblytbnd, texture in 01_common_*.tpf). ER hi -> NR _h, ER low -> NR _l.
B = chr(92)  # backslash (layout image paths are Windows paths)
ATLAS_PAIRS = [("/menu/hi/01_common", "/menu/01_common_h"), ("/menu/low/01_common", "/menu/01_common_l")]


def run(*args):
    r = subprocess.run([str(TOOL), *map(str, args)], capture_output=True, text=True, cwd=ROOT)
    if r.returncode:
        raise RuntimeError(f"NrTool {args[0]}: {(r.stdout + r.stderr)[-1500:]}")
    return r.stdout


def atlases(work, icons, src, staged, extra=None):
    """extra: [{"id", "atlas_png": 160 px picture}] - icons from pictures (the MHW weapons), one strip texture."""
    if extra:
        from PIL import Image
        import weapon_mhw
        strip = Image.new("RGBA", (160 * len(extra), 160))
        for i, e in enumerate(extra):
            strip.paste(Image.open(e["atlas_png"]), (160 * i, 0))
        strip_dds = work / "menu" / "mhw_icon_strip.dds"
        weapon_mhw.bc7_dds(strip, strip_dds, mips=False)
    for er, nr in ATLAS_PAIRS:
        crops = {}  # source atlas texture -> [crop]
        for e in Binder.from_path(src.get("ER", er + ".sblytbnd.dcx")).entries:
            text = e.get_uncompressed_data().decode("utf-8", "ignore")
            atlas = Path(re.search(r'imagePath="([^"]+)"', text).group(1).replace("\\", "/")).stem
            for i in icons:
                m = re.search(r'<SubTexture name="MENU_ItemIcon_%05d\.png"([^>]*)/>' % i, text)
                if m:
                    a = dict(re.findall(r'(\w+)="(\d+)"', m.group(1)))
                    crops.setdefault(atlas, []).append({"name": f"MENU_ItemIcon_{i:05d}", "x": int(a["x"]), "y": int(a["y"]),
                                                        "w": int(a["width"]), "h": int(a["height"])})
        found = {c["name"] for v in crops.values() for c in v}
        if len(found) != len(icons):
            raise RuntimeError(f"{er}: atlas icons missing for {sorted(set(icons) - {int(n[-5:]) for n in found})}")
        mod_tpf, mod_lyt = ROOT / ("mod" + nr + ".tpf.dcx"), ROOT / ("mod" + nr + ".sblytbnd.dcx")
        tpf = work / "menu" / Path(nr + ".tpf.dcx").name
        lyt = work / "menu" / Path(nr + ".sblytbnd.dcx").name
        lyt.write_bytes((mod_lyt if mod_lyt.exists() else src.get("NR", nr + ".sblytbnd.dcx")).read_bytes())
        current = mod_tpf if mod_tpf.exists() else src.get("NR", nr + ".tpf.dcx")
        ids = [e.entry_id for e in Binder.from_path(lyt).entries]
        for n, (atlas, cs) in enumerate(sorted(crops.items())):
            name = f"SB_ItemIcon_ERW_{n}"
            spec = work / "menu" / f"{name}_{Path(nr).name}.json"
            spec.write_text(json.dumps(cs))
            layout = work / "menu" / f"{name}_{Path(nr).name}.layout"
            run("icon-atlas", src.get("ER", er + ".tpf.dcx"), atlas, spec, current, tpf, name, layout)
            if nr.endswith("_l"):  # NR low-res layouts point at the 01_Common/Low folder
                layout.write_text(layout.read_text(encoding="utf-8").replace(B + "01_Common" + B + "High" + B, B + "01_Common" + B + "Low" + B),
                                  encoding="utf-8")
            current = tpf
            existing = [e for e in Binder.from_path(lyt).entries if e.name == name + ".layout"]
            run("binder-set", lyt, existing[0].entry_id if existing else max(ids) + 1 + n, name + ".layout", layout)
        if extra:
            name = "SB_ItemIcon_ERW_MHW"
            source = work / "menu" / f"{name}_source.tpf.dcx"
            run("tpf-from-dds", strip_dds, name + "_source", source)
            spec = work / "menu" / f"{name}_{Path(nr).name}.json"
            spec.write_text(json.dumps([{"name": f"MENU_ItemIcon_{e['id']:05d}", "x": 160 * i, "y": 0, "w": 160, "h": 160}
                                        for i, e in enumerate(extra)]))
            layout = work / "menu" / f"{name}_{Path(nr).name}.layout"
            run("icon-atlas", source, name + "_source", spec, current, tpf, name, layout)
            if nr.endswith("_l"):
                layout.write_text(layout.read_text(encoding="utf-8").replace(B + "01_Common" + B + "High" + B, B + "01_Common" + B + "Low" + B),
                                  encoding="utf-8")
            existing = [e for e in Binder.from_path(lyt).entries if e.name == name + ".layout"]
            ids = [e.entry_id for e in Binder.from_path(lyt).entries]
            run("binder-set", lyt, existing[0].entry_id if existing else max(ids) + 1, name + ".layout", layout)
        staged.update({"menu/" + tpf.name: tpf, "menu/" + lyt.name: lyt})



def stage(work, weapons, src, report):
    icons = sorted({w["_er"]["iconId"] for w in weapons if w["_er"]["iconId"] > 0})
    pattern = r"^MENU_Knowledge_(" + "|".join(f"{i:05d}" for i in icons) + r")\.tpf\.dcx$"
    staged = {}
    for er, nr in PAIRS:
        base = [ROOT / ("mod" + nr + ext) for ext in (".tpfbhd", ".tpfbdt")]
        if not all(p.exists() for p in base):
            base = [src.get("NR", nr + ext) for ext in (".tpfbhd", ".tpfbdt")]
        out = [work / "menu" / Path(nr + ext).name for ext in (".tpfbhd", ".tpfbdt")]
        out[0].parent.mkdir(exist_ok=True)
        r = subprocess.run([str(TOOL), "bxf-add", *map(str, base), *map(str, out),
                            str(src.get("ER", er + ".tpfbhd")), str(src.get("ER", er + ".tpfbdt")), pattern],
                           capture_output=True, text=True, cwd=ROOT)
        if r.returncode:
            raise RuntimeError(f"bxf-add {nr}: {(r.stdout + r.stderr)[-1500:]}")
        staged.update({"menu/" + p.name: p for p in out})
    # the MHW Great Sword: MHW's own weapon-class icon (tools/weapons/weapon_mhw.py icon_images), cloned from an ER
    # weapon's MENU_Knowledge entry
    import weapon_mhw
    mhws = weapon_mhw.all_icon_images(work)  # every MHW weapon (Great Sword first)
    for mhw in mhws:
        for (er, nr), key in zip(PAIRS, ("hi", "low")):
            out = [work / "menu" / Path(nr + ext).name for ext in (".tpfbhd", ".tpfbdt")]
            tmp = [p.with_name("mhw_" + p.name) for p in out]
            run("icon-custom", *out, *tmp, f"MENU_Knowledge_{icons[-1]:05d}.tpf.dcx", mhw["id"], mhw[key])
            for t, o in zip(tmp, out):
                t.replace(o)
    atlases(work, icons, src, staged, mhws)
    report["icons"] = icons + [m["id"] for m in mhws]
    print(f"icons: {icons} -> menu/00_solo_h / _l")
    return staged
