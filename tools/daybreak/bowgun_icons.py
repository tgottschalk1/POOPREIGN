"""Adds the bowguns' menu icons to the menu files chr_shared.py has just written (called at the end of its menu()).
Pictures: extracted/mhw/weapons/bowgun_icons, converted by weapon_mhw.icon_images from the owner's icon sheet."""
import json
from pathlib import Path
import re

from weapons_common import ROOT, binder, leaf, tool

ICONS = ROOT / "extracted/mhw/weapons/bowgun_icons"
NIGHTWATCH = ROOT / "extracted/nightwatch/data/icons"


BLOCK = ROOT / "extracted/block/data/icons"


def pic(i, kind):
    if (BLOCK / f"menu/mhw_icon_{i}_atlas.png").exists():
        return BLOCK / f"menu/mhw_icon_{i}_{kind}"
    folder = NIGHTWATCH if (NIGHTWATCH / f"menu/mhw_icon_{i}_atlas.png").exists() else ICONS
    return folder / f"menu/mhw_icon_{i}_{kind}"


DONOR = "MENU_Knowledge_29104.tpf.dcx"  # an MHW weapon entry of our own icon archive


def gun_icons():
    out = []
    for p in sorted((ROOT / "data/weapons").glob("mhw_*.json")):
        doc = json.loads(p.read_text(encoding="utf-8"))
        i = doc.get("weapon", {}).get("icon", {}).get("id")
        if doc.get("runner") == "gun" and i and i != 29104:  # 29104 = the first slice's placeholder
            if not (ICONS / f"menu/mhw_icon_{i}_hi.dds").exists():
                raise SystemExit(f"icon {i} missing: run tools/weapons/mhw_bowgun_icons.py")
            out.append(i)
    ids = ROOT / "data/nightwatch_ids.json"
    if ids.exists():
        doc = json.loads(ids.read_text(encoding="utf-8"))
        out += [w["icon"] for w in doc["weapons"].values()] + list(doc["goods_icons"].values())
    out += [json.loads(p.read_text(encoding="utf-8"))["weapon"]["icon"] for p in (ROOT / "data/weapons").glob("mc_*.json")]
    return sorted(set(out))


def add(files, work):
    """files: the stream's files/ folder. Returns a list of problems."""
    from PIL import Image
    import weapon_mhw
    icons, bad = gun_icons(), []
    if not icons:
        return bad
    work = Path(work) / "bowgun_icons"
    work.mkdir(parents=True, exist_ok=True)
    strip = Image.new("RGBA", (160 * len(icons), 160))
    for k, i in enumerate(icons):
        strip.paste(Image.open(pic(i, "atlas.png")), (160 * k, 0))
    weapon_mhw.bc7_dds(strip, work / "strip.dds", mips=False)
    name = "SB_ItemIcon_ERW_GUN"
    tool("tpf-from-dds", work / "strip.dds", name + "_source", work / "source.tpf.dcx")
    spec = work / "spec.json"
    spec.write_text(json.dumps([{"name": f"MENU_ItemIcon_{i:05d}", "x": 160 * k, "y": 0, "w": 160, "h": 160} for k, i in enumerate(icons)]))
    for q in ("h", "l"):
        lyt, tpf, layout = files / f"menu/01_common_{q}.sblytbnd.dcx", files / f"menu/01_common_{q}.tpf.dcx", work / f"{q}.layout"
        old = {leaf(e.name): bytes(e.data) for e in binder(lyt).entries}
        tool("icon-atlas", work / "source.tpf.dcx", name + "_source", spec, tpf, work / f"{q}.tpf.dcx", name, layout)
        if q == "l":
            layout.write_text(re.sub(r"(01_Common[\\/])High([\\/])", r"\1Low\2", layout.read_text(encoding="utf-8")), encoding="utf-8")
        tool("binder-set", lyt, max(e.entry_id for e in binder(lyt).entries) + 1, name + ".layout", layout)
        tpf.write_bytes((work / f"{q}.tpf.dcx").read_bytes())
        new = {leaf(e.name): bytes(e.data) for e in binder(lyt).entries}
        text = b"".join(new.values())
        if any(new.get(n) != d for n, d in old.items()) or any(text.count(b"MENU_ItemIcon_%05d.png" % i) != 1 for i in icons):
            bad.append(f"01_common_{q}: gun icons")
        solo = [files / f"menu/00_solo_{q}.{x}" for x in ("tpfbhd", "tpfbdt")]
        for i in icons:
            tmp = [work / f"{q}_{i}.{x}" for x in ("tpfbhd", "tpfbdt")]
            tool("icon-custom", *solo, *tmp, DONOR, i, pic(i, "hi.dds" if q == "h" else "low.dds"))
            for t, s in zip(tmp, solo):
                s.unlink()  # chr_shared hard-links these to our mod: never write through the link
                t.replace(s)
        head = solo[0].read_bytes().replace(b"\0", b"")
        if any(b"MENU_Knowledge_%05d" % i not in head for i in icons):
            bad.append(f"00_solo_{q}: gun icons")
    print("gun icons:", icons, "ok" if not bad else bad)
    return bad
