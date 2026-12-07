"""Unit tests for the html2scratch conversion pipeline."""
import unittest

from h2s.font import CHARSET, CHAR_ADVANCE, build_font_tables, glyph_segments


class TestFont(unittest.TestCase):
    def test_charset_is_printable_ascii(self):
        self.assertEqual(CHARSET[0], " ")
        self.assertEqual(CHARSET[-1], "~")
        self.assertEqual(len(CHARSET), 95)

    def test_glyph_segments_known_char(self):
        segs = glyph_segments("L")
        self.assertGreater(len(segs), 0)
        for x1, y1, x2, y2 in segs:
            self.assertTrue(0 <= x1 <= 4 and 0 <= x2 <= 4)
            self.assertTrue(0 <= y1 <= 6 and 0 <= y2 <= 6)

    def test_unknown_char_falls_back(self):
        fallback = glyph_segments("\x01")
        self.assertEqual(fallback, glyph_segments("?"))

    def test_font_tables_shape(self):
        tables = build_font_tables()
        self.assertEqual(tables["CHARSET"], CHARSET)
        self.assertEqual(len(tables["GI"]), 95)
        self.assertEqual(len(tables["GC"]), 95)
        self.assertGreater(len(tables["GNUM"]), 0)
        self.assertGreater(CHAR_ADVANCE, 0)


if __name__ == "__main__":
    unittest.main()
