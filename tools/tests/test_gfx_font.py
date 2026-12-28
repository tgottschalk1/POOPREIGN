"""Focused SWF glyph decoding checks plus an optional original-font roundtrip.

Run after build_boss_hud.py to include the owner's original 910-glyph fixture;
without it the source-independent shape checks still run. No assets are bundled.
"""
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools/lab"))
from gfx_font import convert_font, draw_shape, read_font


class ShapeTests(unittest.TestCase):
    def test_signed_move_line_and_quadratic_edges(self):
        # A handcrafted closed contour. Source twips: move(-20,-40), straight
        # to(40,-40), curve via(60,0) to(40,40), straight back to(-20,-40).
        fields = []
        def write(value, count):
            fields.append(f"{value & ((1 << count) - 1):0{count}b}")
        write(1, 4); write(0, 4)  # fill bits, line bits
        write(0, 1); write(3, 5); write(7, 5); write(-20, 7); write(-40, 7); write(1, 1)
        write(1, 1); write(1, 1); write(5, 4); write(0, 1); write(0, 1); write(60, 7)
        write(1, 1); write(0, 1); write(5, 4)
        for value in (20, 40, -20, 40): write(value, 7)
        write(1, 1); write(1, 1); write(6, 4); write(1, 1); write(-60, 8); write(-80, 8)
        write(0, 1); write(0, 5)
        bits = "".join(fields)
        bits += "0" * (-len(bits) % 8)
        shape = int(bits, 2).to_bytes(len(bits) // 8)
        from fontTools.pens.recordingPen import RecordingPen
        pen = RecordingPen()
        draw_shape(shape, pen)
        self.assertEqual(pen.value, [
            ("moveTo", ((-1.0, 2.0),)), ("lineTo", ((2.0, 2.0),)),
            ("qCurveTo", ((3.0, 0.0), (2.0, -2.0))),
            ("lineTo", ((-1.0, 2.0),)), ("closePath", ()),
        ])

    def test_truncated_shape_is_rejected(self):
        from fontTools.pens.recordingPen import RecordingPen
        with self.assertRaisesRegex(ValueError, "Truncated"):
            draw_shape(b"\x10\xff", RecordingPen())


SOURCE = ROOT / "extracted/nightreign/boss_hud/source/font.gfx"


@unittest.skipUnless(SOURCE.is_file(), "run build_boss_hud.py to extract the owner's original font fixture")
class OriginalFontTests(unittest.TestCase):
    def test_original_names_metrics_and_vectors_survive_ttf_roundtrip(self):
        from fontTools.ttLib import TTFont
        from fontTools.pens.boundsPen import BoundsPen
        original = read_font(SOURCE)
        self.assertEqual(original.name, "Agmena W1G For Bandai Regular")
        self.assertEqual(len(original.codes), 910)
        with tempfile.TemporaryDirectory() as work:
            ttf = Path(work) / "font.ttf"
            convert_font(SOURCE, ttf)
            first = ttf.read_bytes()
            convert_font(SOURCE, ttf)
            self.assertEqual(first, ttf.read_bytes(), "font conversion must be deterministic")
            with TTFont(ttf) as result:
                cmap = result.getBestCmap()
                self.assertTrue(set("The Pursuer Scorpioness Najka Lud & Zallen 0123456789") <= set(map(chr, cmap)))
                for character in "AgjOQ8é—":
                    code = ord(character)
                    index = original.codes.index(code)
                    name = cmap[code]
                    self.assertEqual(result["hmtx"].metrics[name][0], round(original.advances[index] / 20))
                    # Compare exact quadratic extrema to the emitted integer
                    # TrueType geometry, allowing its <=1-unit rounding.
                    source_bounds = BoundsPen(None)
                    draw_shape(original.shapes[index], source_bounds)
                    rebuilt_bounds = BoundsPen(result.getGlyphSet())
                    result.getGlyphSet()[name].draw(rebuilt_bounds)
                    for before, after in zip(source_bounds.bounds, rebuilt_bounds.bounds):
                        self.assertAlmostEqual(before, after, delta=1.0, msg=character)


if __name__ == "__main__":
    unittest.main()
