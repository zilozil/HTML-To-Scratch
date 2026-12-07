"""Tests for HTML parsing, CSS computation, and layout."""
import unittest

from h2s.css import build_stylesheet, compute_styles
from h2s.htmlparse import parse_html
from h2s.layout import Layout

PAGE = """<html><head><style>
  h1 { color: #ff0000; }
  #box { background: #00ff00; width: 200px; padding: 10px; }
  p { font-size: 14px; }
</style></head><body>
  <h1>Title</h1>
  <div id="box"><p>Hello world text</p></div>
  <button id="btn" onclick="go()">Press</button>
</body></html>"""


class TestHtml(unittest.TestCase):
    def test_parse_structure(self):
        root = parse_html(PAGE)
        tags = [n.tag for n in root.walk()]
        for expected in ("html", "head", "style", "body", "h1", "div",
                         "p", "button"):
            self.assertIn(expected, tags)
        btn = root.find_all("button")[0]
        self.assertEqual(btn.attrs.get("onclick"), "go()")

    def test_script_text_preserved(self):
        root = parse_html("<body><script>var a = 1;</script></body>")
        script = root.find_all("script")[0]
        self.assertIn("var a = 1;", script.text)


class TestCss(unittest.TestCase):
    def test_specificity_and_colors(self):
        root = parse_html(PAGE)
        sheet = build_stylesheet(root)
        styles = compute_styles(root, sheet)
        h1 = root.find_all("h1")[0]
        self.assertEqual(styles[id(h1)]["color"], "#ff0000")
        box = root.find_all("div")[0]
        self.assertEqual(styles[id(box)]["background-color"], "#00ff00")

    def test_inheritance(self):
        root = parse_html(PAGE)
        sheet = build_stylesheet(root)
        styles = compute_styles(root, sheet)
        p = root.find_all("p")[0]
        self.assertAlmostEqual(float(styles[id(p)]["font-size"]), 14.0,
                               delta=0.5)


class TestLayout(unittest.TestCase):
    def _boxes(self, page=PAGE):
        root = parse_html(page)
        sheet = build_stylesheet(root)
        styles = compute_styles(root, sheet)
        layout = Layout(root, styles, page_w=480)
        tops = layout.layout()
        all_boxes = []

        def collect(b):
            all_boxes.append(b)
            for c in b.children:
                collect(c)
        for t in tops:
            collect(t)
        return layout, all_boxes

    def test_blocks_stack_vertically(self):
        layout, boxes = self._boxes()
        by_tag = {}
        for b in boxes:
            by_tag.setdefault(b.node.tag, []).append(b)
        h1, div = by_tag["h1"][0], by_tag["div"][0]
        self.assertGreater(div.y, h1.y)

    def test_width_constrained(self):
        layout, boxes = self._boxes()
        div = next(b for b in boxes if b.node.tag == "div")
        self.assertLessEqual(div.w, 480)

    def test_canvas_sized_from_attrs(self):
        page = ('<body><canvas id="cv" width="440" height="240">'
                '</canvas></body>')
        layout, boxes = self._boxes(page)
        cv = next(b for b in boxes if b.node.tag == "canvas")
        self.assertAlmostEqual(cv.w, 440, delta=1)
        self.assertAlmostEqual(cv.h, 240, delta=1)


if __name__ == "__main__":
    unittest.main()
