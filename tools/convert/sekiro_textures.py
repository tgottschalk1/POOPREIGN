"""Static native material bake for Sekiro's unsupported Demon ghost-arm shader."""
import json
from pathlib import Path
import struct
import numpy as np
from PIL import Image


def _bc7(image, path):
    import etcpak
    w, h = image.size
    levels, data, current = 0, b"", image
    while True:
        cw, ch = current.size
        data += etcpak.compress_bc7(current.tobytes("raw", "RGBA"), cw, ch, None)
        levels += 1
        if cw <= 4 or ch <= 4:
            break
        current = current.resize((max(4, cw // 2), max(4, ch // 2)), Image.Resampling.BOX)
    flags = 0x1 | 0x2 | 0x4 | 0x1000 | 0x20000 | 0x80000
    header = struct.pack("<4sIIIIIII44x", b"DDS ", 124, flags, h, w, (w // 4) * (h // 4) * 16, 0, levels)
    header += struct.pack("<II4s20x", 32, 4, b"DX10")
    header += struct.pack("<IIII4x", 0x1000 | 0x400000 | 8, 0, 0, 0)
    header += struct.pack("<IIIII", 99, 3, 0, 1, 0)
    path.write_bytes(header + data)


def ghost_arm(work, source_binder, tool):
    """Use the source shader's primary tint and emissive tint; retain its original alpha mask.

    This bakes the static material. Sekiro's procedural scrolling and layered ghost
    shader are not reproduced by the native AMSN material.
    """
    work = Path(work)
    report = json.loads((work / "model_report.json").read_text())
    material = next(m for m in report["materials"] if m["source_mtd"] == "c7020_arm_test.mtd")
    params = {p["Name"]: p["Value"] for p in material["source_parameters"]}
    prefix = "Character_Ghost_scroll_test2_snp_0_"
    tint = np.array(params[prefix + "color_0"][:3]) * params[prefix + "color_0-Intensity"]
    glow = np.array(params[prefix + "color_2"][:3]) * params[prefix + "color_2-Intensity"]
    dds = work / "ghost_source"
    tool("tpf-dump", source_binder, dds)
    source = np.array(Image.open(dds / "c7020_arm_a.dds").convert("RGBA"), dtype=float) / 255
    config = {}
    for kind, rgb in (("a", source[:, :, :3] * tint), ("em", source[:, :, 3:4] * glow)):
        pixels = np.concatenate((np.clip(rgb, 0, 1), source[:, :, 3:4]), axis=2)
        output = work / f"c7020_arm_native_{kind}.dds"
        _bc7(Image.fromarray(np.uint8(np.round(pixels * 255)), "RGBA"), output)
        config[kind] = str(output)
    path = work / "ghost_textures.json"
    path.write_text(json.dumps(config))
    (work / "ghost_material_report.json").write_text(json.dumps({"source_mtd": material["source_mtd"],
        "source_tint": tint.tolist(), "source_emission": glow.tolist(), "source_mask_preserved": True,
        "limitation": "Static source tint/emission bake; procedural scrolling and layered ghost shading remain approximated"}, indent=2))
    return path
