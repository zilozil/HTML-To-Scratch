"""Tests for 3D detection and mesh extraction."""
import unittest

from h2s.three_d import (box_edges, detect_3d, extract_buffer_meshes,
                         extract_three_meshes, normalize_scene, sphere_mesh,
                         torus_mesh)

from h2s.render import Runtime
from h2s.scratch import Project

THREE_PAGE = """
var renderer = new THREE.WebGLRenderer();
var scene = new THREE.Scene();
var geo = new THREE.BoxGeometry(60, 60, 60);
var mesh = new THREE.Mesh(geo);
mesh.position.set(10, 0, 0);
var mat = new THREE.MeshBasicMaterial({color: 0x66aaff});
"""


class TestDetect3D(unittest.TestCase):
    def test_three_js_detected(self):
        ok, score, reasons = detect_3d(THREE_PAGE)
        self.assertTrue(ok)
        self.assertGreaterEqual(score, 4)
        self.assertTrue(any("three" in r for r in reasons))

    def test_plain_dom_not_detected(self):
        ok, _, _ = detect_3d("<html><body><p>hello</p></body></html>")
        self.assertFalse(ok)

    def test_webgl_context_detected(self):
        ok, _, _ = detect_3d("var gl = canvas.getContext('webgl');")
        self.assertTrue(ok)

    def test_float32array_detected(self):
        ok, _, _ = detect_3d(
            "var gl = canvas.getContext('webgl');"
            "var buf = new Float32Array([0,0,0]);")
        self.assertTrue(ok)


class TestMeshExtraction(unittest.TestCase):
    def test_box_edges(self):
        verts, edges = box_edges(1, 1, 1)
        self.assertEqual(len(verts), 8)
        self.assertEqual(len(edges), 12)

    def test_sphere_mesh_shape(self):
        verts, edges = sphere_mesh(1.0)
        self.assertGreater(len(verts), 8)
        self.assertGreater(len(edges), 8)

    def test_torus_mesh_shape(self):
        verts, edges = torus_mesh(1.0, 0.3)
        self.assertGreater(len(verts), 8)

    def test_extract_three(self):
        meshes = extract_three_meshes(THREE_PAGE)
        self.assertEqual(len(meshes), 1)
        verts, edges = meshes[0]["verts"], meshes[0]["edges"]
        self.assertEqual(len(verts), 8)
        self.assertEqual(len(edges), 12)
        xs = [v[0] for v in verts]
        self.assertGreater(max(xs), 5)
        self.assertGreater(min(xs), -35)

    def test_extract_buffer_triangles(self):
        js = ("var arr = new Float32Array(["
              "0,0,0, 1,0,0, 0,1,0,  1,0,0, 1,1,0, 0,1,0]);")
        meshes = extract_buffer_meshes(js)
        self.assertEqual(len(meshes), 1)
        self.assertEqual(len(meshes[0]["verts"]), 6)
        self.assertEqual(len(meshes[0]["edges"]), 6)

    def test_normalize_scene(self):
        project = Project()
        rt = Runtime(project, 480, 360, mode="3d")
        verts, edges = box_edges(9, 9, 9)
        info = normalize_scene(rt, [{"verts": verts, "edges": edges,
                                     "color": "#ff0000"}])
        self.assertGreater(info.get("verts", 0), 0)


if __name__ == "__main__":
    unittest.main()
