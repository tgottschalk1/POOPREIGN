"""MONSTER HUNTER: WORLD .tex -> PIL image (mip 0). Own reader.

Header: "TEX\\0", u32 version 0x10, ..., u32 mip count @0x14, u32 width @0x18, u32 height @0x1C, u32 depth @0x20,
u32 format @0x24, ..., u64 mip offsets from 0xB8. Formats seen on Rathalos (sizes check the block rates):
23 BC1 sRGB (base colour), 26 BC5 (normal XY), 30 BC7 sRGB (RMT: roughness / metal / translucency).
The payload is wrapped in a DX10 DDS header so Pillow's BCn decoder does the decoding.
"""
import io
from pathlib import Path
import struct

from PIL import Image

# MHW format -> (DXGI format, bytes per 4x4 block or None for 4 bytes / pixel)
FORMATS = {
    7: (28, None), 9: (28, None),          # R8G8B8A8
    22: (71, 8), 23: (71, 8),              # BC1 (sRGB decoded as UNORM: same blocks)
    24: (80, 8), 25: (80, 8),              # BC4
    26: (83, 16),                          # BC5
    28: (95, 16),                          # BC6H uf16
    29: (98, 16), 30: (98, 16),            # BC7 (sRGB decoded as UNORM: same blocks)
    31: (98, 16),                          # BC7 (base colour of the later monsters: decodes smooth as BC7, noise as BC3)
}


def header(path):
    data = Path(path).read_bytes()[:0xC0]
    if data[:4] != b"TEX\0":
        raise ValueError(f"{path}: not a MHW .tex")
    mips, width, height, depth, fmt = struct.unpack_from("<5I", data, 0x14)
    return {"mips": mips, "width": width, "height": height, "format": fmt}


def read(path):
    data = Path(path).read_bytes()
    h = header(path)
    if h["format"] not in FORMATS:
        raise ValueError(f"{path}: unsupported MHW texture format {h['format']}")
    dxgi, block = FORMATS[h["format"]]
    w, hgt = h["width"], h["height"]
    first = struct.unpack_from("<Q", data, 0xB8)[0]
    size = ((w + 3) // 4) * ((hgt + 3) // 4) * block if block else w * hgt * 4
    payload = data[first:first + size]
    flags = 0x1 | 0x2 | 0x4 | 0x1000 | 0x80000
    dds = b"DDS " + struct.pack("<7I", 124, flags, hgt, w, size, 0, 1) + b"\0" * 44
    dds += struct.pack("<2I4s5I", 32, 0x4, b"DX10", 0, 0, 0, 0, 0)  # pixel format: FourCC DX10
    dds += struct.pack("<5I", 0x1000, 0, 0, 0, 0)                   # caps
    dds += struct.pack("<5I", dxgi, 3, 0, 1, 0)                      # DX10 header: 2D texture
    return Image.open(io.BytesIO(dds + payload)).copy()


if __name__ == "__main__":
    import sys
    for p in sys.argv[1:]:
        h = header(p)
        img = read(p)
        out = Path(p).with_suffix(".png")
        img.save(out)
        print(f"{p}: {h['width']}x{h['height']} format {h['format']} mips {h['mips']} -> {out} ({img.mode})")
