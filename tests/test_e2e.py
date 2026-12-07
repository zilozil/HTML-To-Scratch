"""End-to-end tests: convert the bundled examples and validate the .sb3."""
import json
import os
import tempfile
import unittest
import zipfile

from h2s.cli import build, main
from h2s.scratch import validate_project

EXAMPLES = os.path.join(os.path.dirname(os.path.dirname(__file__)), "examples")


def example(name):
    with open(os.path.join(EXAMPLES, name), encoding="utf-8") as f:
        return f.read()


class TestEndToEnd(unittest.TestCase):
    def test_dom_example(self):
        project, report = build(example("dom.html"))
        self.assertEqual(validate_project(project.to_dict()), [])
        self.assertEqual(report["mode"], "2d")
        self.assertGreater(report["click_handlers"], 0)
        self.assertGreater(report["blocks"], 100)

    def test_canvas_game_example(self):
        project, report = build(example("canvas-game.html"))
        self.assertEqual(validate_project(project.to_dict()), [])
        self.assertEqual(report["frame_functions"], ["frame"])
        self.assertIn("up arrow", report["key_handlers"])
        self.assertIn("down arrow", report["key_handlers"])

    def test_platformer_example(self):
        project, report = build(example("platformer.html"))
        self.assertEqual(validate_project(project.to_dict()), [])
        self.assertEqual(report["frame_functions"], ["frame"])
        for key in ("left arrow", "right arrow", "space"):
            self.assertIn(key, report["key_handlers"])
        self.assertEqual(report["warnings"], [])

    def test_three_d_example_autodetected(self):
        project, report = build(example("three-d.html"))
        self.assertEqual(validate_project(project.to_dict()), [])
        self.assertEqual(report["mode"], "3d")
        self.assertGreaterEqual(report["detection_score"], 4)
        self.assertGreater(report["meshes"]["verts"], 0)
        self.assertGreater(report["meshes"]["edges"], 0)

    def test_mode_2d_forces_2d(self):
        _, report = build(example("three-d.html"), mode="2d")
        self.assertEqual(report["mode"], "2d")

    def test_mode_3d_forces_3d(self):
        _, report = build(example("dom.html"), mode="3d")
        self.assertEqual(report["mode"], "3d")

    def test_cli_writes_sb3(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = os.path.join(tmp, "dom.sb3")
            rc = main([os.path.join(EXAMPLES, "dom.html"), "-o", out])
            self.assertEqual(rc, 0)
            self.assertTrue(os.path.exists(out))
            with zipfile.ZipFile(out) as z:
                data = json.loads(z.read("project.json"))
            self.assertEqual(validate_project(data), [])


if __name__ == "__main__":
    unittest.main()
