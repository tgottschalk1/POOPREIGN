"""Convert an original Scaleform/SWF DefineFont3 vector font to a local TTF.

Nightreign's /font/eu_std/font.gfx exports MenuFont_01 as Agmena W1G For
Bandai Regular. DefineFont3 stores the same quadratic outline data as TrueType,
in 20x SWF font units: divide by 20 and invert Y, retaining advances/kerning.
No raster tracing or substitute font is used. Requires the fonttools package.
"""

from dataclasses import dataclass
from pathlib import Path
import struct


class Bits:
    def __init__(self, data, position=0):
        self.data, self.position = data, position

    def read(self, count, signed=False):
        if count < 0 or self.position + count > len(self.data) * 8:
            raise ValueError("Truncated SWF bit stream")
        value = 0
        for _ in range(count):
            value = (value << 1) | ((self.data[self.position // 8] >> (7 - self.position % 8)) & 1)
            self.position += 1
        return value - (1 << count) if signed and count and value & (1 << (count - 1)) else value

    def align(self):
        self.position = (self.position + 7) // 8 * 8


def rectangle(data, position):
    bits = Bits(data, position * 8)
    count = bits.read(5)
    result = tuple(bits.read(count, True) for _ in range(4))
    bits.align()
    return result, bits.position // 8


def tags(data, position):
    while position + 2 <= len(data):
        value = struct.unpack_from("<H", data, position)[0]
        position += 2
        kind, size = value >> 6, value & 63
        if size == 63:
            size = struct.unpack_from("<I", data, position)[0]
            position += 4
        if position + size > len(data):
            raise ValueError("SWF tag extends beyond the file")
        yield kind, data[position:position + size]
        position += size
        if kind == 0:
            return


@dataclass
class VectorFont:
    name: str
    codes: tuple
    shapes: list
    advances: tuple
    ascent: int
    descent: int
    leading: int
    kerning: list
    flags: int


def read_font(path, export_name="MenuFont_01"):
    data = Path(path).read_bytes()
    if data[:3] not in (b"GFX", b"FWS"):
        raise ValueError("Expected an uncompressed GFX/SWF file")
    declared_size = struct.unpack_from("<I", data, 4)[0]
    if declared_size > len(data) or declared_size < 12 or any(data[declared_size:]):
        raise ValueError("GFX/SWF file size mismatch")
    # The archive aligns the movie to 16 bytes with zero padding.
    data = data[:declared_size]
    _, position = rectangle(data, 8)
    records = list(tags(data, position + 4))
    exported = {}
    for kind, record in records:
        if kind not in (56, 76):
            continue
        position = 2
        for _ in range(struct.unpack_from("<H", record)[0]):
            font_id = struct.unpack_from("<H", record, position)[0]
            position += 2
            end = record.index(0, position)
            exported[record[position:end].decode("utf-8")] = font_id
            position = end + 1
    wanted = exported.get(export_name)
    if wanted is None:
        raise ValueError(f"Font export not found: {export_name}")
    matches = [record for kind, record in records if kind == 75 and struct.unpack_from("<H", record)[0] == wanted]
    if len(matches) != 1:
        raise ValueError(f"Expected one DefineFont3 for {export_name}, got {len(matches)}")
    record = matches[0]
    flags, name_size = record[2], record[4]
    if not flags & 0x80:
        raise ValueError("DefineFont3 must include its original layout metrics")
    name = record[5:5 + name_size].rstrip(b"\0").decode("utf-8")
    position = 5 + name_size
    count = struct.unpack_from("<H", record, position)[0]
    start = position + 2
    offset_format = "I" if flags & 8 else "H"
    offset_size = struct.calcsize("<" + offset_format)
    offsets = struct.unpack_from("<" + offset_format * (count + 1), record, start)
    if offsets[0] != (count + 1) * offset_size or list(offsets) != sorted(offsets):
        raise ValueError("Invalid DefineFont3 glyph offsets")
    shapes = [record[start + a:start + b] for a, b in zip(offsets, offsets[1:])]
    position = start + offsets[-1]
    code_format = "H" if flags & 4 else "B"
    code_size = struct.calcsize("<" + code_format)
    codes = struct.unpack_from("<" + code_format * count, record, position)
    if len(set(codes)) != len(codes):
        raise ValueError("Duplicate DefineFont3 character codes")
    position += count * code_size
    ascent, descent, leading = struct.unpack_from("<hhh", record, position)
    position += 6
    advances = struct.unpack_from("<" + "h" * count, record, position)
    position += count * 2
    for _ in range(count):
        _, position = rectangle(record, position)
    kern_count = struct.unpack_from("<H", record, position)[0]
    position += 2
    kerning = []
    for _ in range(kern_count):
        left, right, adjustment = struct.unpack_from("<" + code_format * 2 + "h", record, position)
        kerning.append((left, right, adjustment))
        position += code_size * 2 + 2
    if position != len(record):
        raise ValueError("Unconsumed DefineFont3 layout data")
    return VectorFont(name, codes, shapes, advances, ascent, descent, leading, kerning, flags)


def draw_shape(data, pen):
    """Decode glyph SHAPE records, preserving straight and quadratic edges."""
    bits = Bits(data)
    fill_bits, line_bits = bits.read(4), bits.read(4)
    x = y = 0
    contour_open = False
    point = lambda a, b: (a / 20.0, -b / 20.0)
    while True:
        if bits.read(1):
            straight = bits.read(1)
            count = bits.read(4) + 2
            if not contour_open:
                pen.moveTo(point(x, y))
                contour_open = True
            if straight:
                if bits.read(1):
                    dx, dy = bits.read(count, True), bits.read(count, True)
                elif bits.read(1):
                    dx, dy = 0, bits.read(count, True)
                else:
                    dx, dy = bits.read(count, True), 0
                x, y = x + dx, y + dy
                pen.lineTo(point(x, y))
            else:
                cx, cy = x + bits.read(count, True), y + bits.read(count, True)
                x, y = cx + bits.read(count, True), cy + bits.read(count, True)
                pen.qCurveTo(point(cx, cy), point(x, y))
            continue
        state = bits.read(5)
        if state == 0:
            if contour_open:
                pen.closePath()
            return
        if state & 1:
            if contour_open:
                pen.closePath()
                contour_open = False
            count = bits.read(5)
            x, y = bits.read(count, True), bits.read(count, True)
        if state & 2:
            bits.read(fill_bits)
        if state & 4:
            bits.read(fill_bits)
        if state & 8:
            bits.read(line_bits)
        if state & 16:
            raise ValueError("Unexpected new style table inside a font glyph")


def convert_font(source, target):
    try:
        from fontTools.fontBuilder import FontBuilder
        from fontTools.pens.ttGlyphPen import TTGlyphPen
        from fontTools.ttLib import TTFont, newTable
        from fontTools.ttLib.tables._k_e_r_n import KernTable_format_0
    except ImportError as error:
        raise RuntimeError("Native font extraction requires fonttools; install it in the tools Python environment") from error
    font = read_font(source)
    names = {code: f"uni{code:04X}" for code in font.codes}
    order = [".notdef"] + [names[code] for code in font.codes]
    glyphs, metrics = {}, {}
    glyphs[".notdef"] = TTGlyphPen(None).glyph()
    metrics[".notdef"] = (512, 0)
    for code, shape, advance in zip(font.codes, font.shapes, font.advances):
        pen = TTGlyphPen(None)
        draw_shape(shape, pen)
        glyph = pen.glyph()
        if glyph.numberOfContours:
            glyph.recalcBounds(None)
        name = names[code]
        glyphs[name] = glyph
        metrics[name] = (round(advance / 20), getattr(glyph, "xMin", 0))
    builder = FontBuilder(1024, isTTF=True)
    builder.setupGlyphOrder(order)
    builder.setupCharacterMap(names)
    builder.setupGlyf(glyphs)
    builder.setupHorizontalMetrics(metrics)
    ascent, descent, gap = round(font.ascent / 20), -round(font.descent / 20), round(font.leading / 20)
    builder.setupHorizontalHeader(ascent=ascent, descent=descent, lineGap=gap)
    builder.setupNameTable({
        "familyName": font.name, "styleName": "Regular", "fullName": font.name,
        "psName": "AgmenaW1GForBandai-Regular", "uniqueFontIdentifier": "BossLab-local-MenuFont_01",
        "version": "Version 1.000; local conversion from original Nightreign DefineFont3",
    })
    builder.setupOS2(sTypoAscender=ascent, sTypoDescender=descent, sTypoLineGap=gap,
                    usWinAscent=ascent, usWinDescent=-descent)
    builder.setupPost()
    # A rebuild from identical original assets must emit identical bytes.
    builder.font.recalcTimestamp = False
    builder.font["head"].created = builder.font["head"].modified = 2082844800
    if font.kerning:
        table = newTable("kern")
        table.version = 0
        kern = KernTable_format_0()
        kern.version, kern.coverage = 0, 1
        kern.kernTable = {(names[a], names[b]): round(amount / 20) for a, b, amount in font.kerning if a in names and b in names}
        table.kernTables = [kern]
        builder.font["kern"] = table
    target = Path(target)
    target.parent.mkdir(parents=True, exist_ok=True)
    builder.save(target)
    # Reopen the actual emitted TTF and validate the full cmap and its advances.
    with TTFont(target) as check:
        cmap = check.getBestCmap()
        if set(cmap) != set(font.codes):
            raise ValueError("Native font TTF cmap readback mismatch")
        for code, advance in zip(font.codes, font.advances):
            if check["hmtx"].metrics[cmap[code]][0] != round(advance / 20):
                raise ValueError(f"Native font advance readback mismatch for U+{code:04X}")
    return {"source_name": font.name, "export": "MenuFont_01", "glyphs": len(font.codes),
            "kerning_pairs": len(font.kerning), "units_per_em": 1024,
            "conversion": "DefineFont3 quadratic vectors / 20, inverted Y; original advances and kerning"}
