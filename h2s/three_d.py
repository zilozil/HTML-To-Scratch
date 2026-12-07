"""3D game mode: auto-detection, mesh extraction, scene wiring.

Detection scores the page for WebGL / three.js / babylon.js / CSS 3D
signals. Meshes are extracted from THREE.* geometry constructors, from
Float32Array vertex soup (WebGL buffers) or fall back to a demo cube.
All rendering is wireframe-through-pen: the runtime rotates and projects
vertices every frame.
"""
from __future__ import annotations

import math
import re

MAX_VERTS = 800
MAX_EDGES = 500


def detect_3d(source: str) -> tuple[bool, int, list[str]]:
    """Return (is_3d, score, reasons)."""
    lower = source.lower()
    score = 0
    reasons = []

    def add(pts, why):
        nonlocal score
        score += pts
        reasons.append(why)

    if "webgl" in lower:
        add(3, "webgl reference")
    if re.search(r"getcontext\s*\(\s*['\"]webgl", lower):
        add(4, "webgl canvas context")
    if "three" in lower and ("three.js" in lower or "THREE." in source):
        add(3, "three.js")
    if "babylon" in lower:
        add(3, "babylon.js")
    if re.search(r"\bfloat32array\b", lower):
        add(2, "Float32Array vertex buffer")
    for css3d in ("perspective(", "rotate3d", "translate3d", "matrix3d",
                  "rotatex", "rotatey", "rotatez", "preserve-3d"):
        if css3d in lower:
            add(2, "CSS 3D transform: %s" % css3d)
            break
    if "<canvas" in lower:
        add(1, "canvas element")
    for kw in ("camera", "mesh", "vertex", "renderer", "scene"):
        if kw in lower:
            add(1, "3D keyword: %s" % kw)
            break
    if re.search(r"\bgl_\w+", lower):
        add(2, "GLSL identifier")
    return score >= 4, score, reasons


# ---------------------------------------------------------------------------
# Mesh generation helpers. Vertices are (x, y, z); edges are index pairs.
# Y is up in generated data; the runtime renders y up (flips on projection).
# ---------------------------------------------------------------------------

def box_edges(w=1.0, h=1.0, d=1.0):
    x, y, z = w / 2, h / 2, d / 2
    v = [(-x, -y, -z), (x, -y, -z), (x, y, -z), (-x, y, -z),
         (-x, -y, z), (x, -y, z), (x, y, z), (-x, y, z)]
    e = [(0, 1), (1, 2), (2, 3), (3, 0), (4, 5), (5, 6), (6, 7), (7, 4),
         (0, 4), (1, 5), (2, 6), (3, 7)]
    return v, e


def circle_edges(r, segments, axis="y", offset=0.0):
    pts = []
    for i in range(segments):
        a = 2 * math.pi * i / segments
        if axis == "y":
            pts.append((r * math.cos(a), offset, r * math.sin(a)))
        elif axis == "x":
            pts.append((offset, r * math.cos(a), r * math.sin(a)))
        else:
            pts.append((r * math.cos(a), r * math.sin(a), offset))
    return pts


def polyline_edges(pts, closed=True):
    e = []
    for i in range(len(pts) - 1):
        e.append((i, i + 1))
    if closed and len(pts) > 2:
        e.append((len(pts) - 1, 0))
    return pts, e


def merge_meshes(*parts):
    verts, edges = [], []
    for pts, es in parts:
        base = len(verts)
        verts.extend(pts)
        edges.extend((a + base, b + base) for a, b in es)
    return verts, edges


def sphere_mesh(r=1.0, rings=3, segments=10):
    parts = []
    for k in range(rings):
        lat = -math.pi / 2 + math.pi * (k + 1) / (rings + 1)
        rr = r * math.cos(lat)
        y = r * math.sin(lat)
        pts = [(rr * math.cos(2 * math.pi * i / segments), y,
                rr * math.sin(2 * math.pi * i / segments))
               for i in range(segments)]
        parts.append(polyline_edges(pts))
    for k in range(2):
        lon = 2 * math.pi * k / 4
        pts = [(r * math.sin(math.pi * i / segments) * math.cos(lon),
                r * math.cos(math.pi * i / segments),
                r * math.sin(math.pi * i / segments) * math.sin(lon))
               for i in range(segments + 1)]
        parts.append(polyline_edges(pts, closed=False))
    return merge_meshes(*parts)


def cone_mesh(r=1.0, h=1.0, segments=10):
    base = circle_edges(r, segments, "y", -h / 2)
    base_pts, base_es = polyline_edges(base)
    apex = (0.0, h / 2, 0.0)
    verts = list(base_pts) + [apex]
    apex_i = len(verts) - 1
    es = list(base_es)
    for i in range(0, segments, max(1, segments // 6)):
        es.append((i, apex_i))
    return verts, es


def cylinder_mesh(r=1.0, h=1.0, segments=10):
    top = circle_edges(r, segments, "y", h / 2)
    bot = circle_edges(r, segments, "y", -h / 2)
    tp, te = polyline_edges(top)
    bp, be = polyline_edges(bot)
    verts, edges = merge_meshes((tp, te), (bp, be))
    n = len(tp)
    for i in range(0, segments, max(1, segments // 6)):
        edges.append((i, i + n))
    return verts, edges


def torus_mesh(R=1.0, r=0.35, major=10, minor=4):
    verts, edges = [], []
    for i in range(major):
        a = 2 * math.pi * i / major
        ca, sa = math.cos(a), math.sin(a)
        ring = []
        for j in range(minor):
            b = 2 * math.pi * j / minor
            rr = R + r * math.cos(b)
            ring.append((rr * ca, r * math.sin(b), rr * sa))
        base = len(verts)
        verts.extend(ring)
        for j in range(minor):
            edges.append((base + j, base + (j + 1) % minor))
        if i > 0:
            prev = base - minor
            for j in range(minor):
                edges.append((prev + j, base + j))
    return verts, edges


def plane_mesh(w=1.0, h=1.0):
    x, z = w / 2, h / 2
    v = [(-x, 0, -z), (x, 0, -z), (x, 0, z), (-x, 0, z)]
    e = [(0, 1), (1, 2), (2, 3), (3, 0), (0, 2)]
    return v, e


def platonic_mesh(kind, r=1.0):
    t = (1.0 + math.sqrt(5.0)) / 2
    if kind == "Tetrahedron":
        v = [(1, 1, 1), (1, -1, -1), (-1, 1, -1), (-1, -1, 1)]
        e = [(0, 1), (0, 2), (0, 3), (1, 2), (1, 3), (2, 3)]
    elif kind == "Octahedron":
        v = [(1, 0, 0), (-1, 0, 0), (0, 1, 0), (0, -1, 0), (0, 0, 1),
             (0, 0, -1)]
        e = [(0, 2), (0, 3), (0, 4), (0, 5), (1, 2), (1, 3), (1, 4), (1, 5),
             (2, 4), (4, 3), (3, 5), (5, 2)]
    else:  # Icosahedron
        v = [(-1, t, 0), (1, t, 0), (-1, -t, 0), (1, -t, 0),
             (0, -1, t), (0, 1, t), (0, -1, -t), (0, 1, -t),
             (t, 0, -1), (t, 0, 1), (-t, 0, -1), (-t, 0, 1)]
        e = [(0, 1), (0, 5), (0, 7), (0, 10), (0, 11), (1, 5), (1, 7), (1, 8),
             (1, 9), (2, 3), (2, 4), (2, 6), (2, 10), (2, 11), (3, 4), (3, 6),
             (3, 8), (3, 9), (4, 5), (4, 9), (4, 11), (5, 9), (5, 11), (6, 7),
             (6, 8), (6, 10), (7, 8), (7, 10), (8, 9), (10, 11)]
    n = math.sqrt(sum(c * c for p in v for c in p) / len(v)) or 1.0
    scale = r / (max(max(abs(c) for c in p) for p in v) or 1.0)
    return [(p[0] * scale, p[1] * scale, p[2] * scale) for p in v], e


PRIM_GENERATORS = {
    "Box": lambda args: box_edges(*[a if a else 1.0 for a in
                                    (args + [0, 0, 0])[:3]] or (1, 1, 1)),
    "Sphere": lambda args: sphere_mesh(args[0] if args else 1.0),
    "Cone": lambda args: cone_mesh(args[0] if args else 1.0,
                                   (args[1] if len(args) > 1 else 1.0)),
    "Cylinder": lambda args: cylinder_mesh(args[0] if args else 1.0,
                                           (args[1] if len(args) > 1
                                            else 1.0)),
    "Torus": lambda args: torus_mesh(args[0] if args else 1.0,
                                     (args[1] if len(args) > 1 else 0.35)),
    "Plane": lambda args: plane_mesh(args[0] if args else 1.0,
                                     (args[1] if len(args) > 1 else 1.0)),
    "Icosahedron": lambda args: platonic_mesh("Icosahedron",
                                              args[0] if args else 1.0),
    "Octahedron": lambda args: platonic_mesh("Octahedron",
                                             args[0] if args else 1.0),
    "Tetrahedron": lambda args: platonic_mesh("Tetrahedron",
                                              args[0] if args else 1.0),
}


def parse_number(s: str) -> float:
    try:
        return float(s)
    except ValueError:
        return 0.0


def extract_three_meshes(js: str) -> list[dict]:
    """Extract meshes from THREE.* constructor usage."""
    meshes = []
    geos = []
    for m in re.finditer(
            r"new\s+THREE\.(\w+?)Geometry\s*\(([^)]*)\)", js):
        kind = m.group(1)
        raw_args = [a.strip() for a in m.group(2).split(",") if a.strip()]
        args = []
        for a in raw_args:
            try:
                args.append(float(a))
            except ValueError:
                args.append(0.0)
        if kind in PRIM_GENERATORS:
            try:
                geos.append(PRIM_GENERATORS[kind](args))
            except Exception:
                geos.append(box_edges(1, 1, 1))
    colors = [("#" + c[-6:].lower()) for c in
              re.findall(r"0x([0-9a-fA-F]{6})", js)]
    positions = [(float(m.group(1)), float(m.group(2)), float(m.group(3)))
                 for m in re.finditer(
                     r"\.position\.set\s*\(\s*([-\d.eE+]+)\s*,"
                     r"\s*([-\d.eE+]+)\s*,\s*([-\d.eE+]+)\s*\)", js)]
    color_idx = 0
    for i, (verts, edges) in enumerate(geos):
        off = positions[i] if i < len(positions) else (0, 0, 0)
        color = colors[i] if i < len(colors) else "#66aaff"
        meshes.append({
            "verts": [(v[0] + off[0], v[1] + off[1], v[2] + off[2])
                      for v in verts],
            "edges": edges,
            "color": color,
        })
    return meshes


def extract_buffer_meshes(js: str) -> list[dict]:
    """Extract wireframe from Float32Array position buffers (triangles)."""
    meshes = []
    for m in re.finditer(r"new\s+Float32Array\s*\(\s*\[([^\]]{16,})\]",
                         js):
        try:
            nums = [float(x) for x in
                    re.findall(r"-?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?",
                               m.group(1))]
        except ValueError:
            continue
        if len(nums) < 9 or len(nums) % 3 != 0:
            continue
        verts = [(nums[i], nums[i + 1], nums[i + 2])
                 for i in range(0, len(nums), 3)]
        span = max(max(abs(c) for c in v) for v in verts) or 1.0
        if span > 100000 or span < 1e-6:
            continue
        edges = []
        for t in range(len(verts) // 3):
            a, b, c = 3 * t, 3 * t + 1, 3 * t + 2
            edges.extend([(a, b), (b, c), (c, a)])
        meshes.append({"verts": verts, "edges": edges, "color": "#33ff66"})
        if len(meshes) >= 4:
            break
    return meshes


def normalize_scene(rt, meshes: list[dict]) -> dict:
    """Scale + center meshes into the runtime's vertex/edge lists."""
    all_verts = []
    edge_specs = []
    for mesh in meshes:
        base = len(all_verts)
        all_verts.extend(mesh["verts"])
        for a, b in mesh["edges"]:
            edge_specs.append((base + a, base + b, mesh["color"]))
    if not all_verts:
        verts, edges = box_edges(1, 1, 1)
        all_verts = list(verts)
        edge_specs = [(a, b, "#66aaff") for a, b in edges]
    xs = [v[0] for v in all_verts]
    ys = [v[1] for v in all_verts]
    zs = [v[2] for v in all_verts]
    cx, cy, cz = (max(xs) + min(xs)) / 2, (max(ys) + min(ys)) / 2, \
                 (max(zs) + min(zs)) / 2
    extent = max(max(xs) - min(xs), max(ys) - min(ys), max(zs) - min(zs),
                 1e-6)
    scale = 110.0 / extent
    idx_map = {}
    vcount = 0
    for v in all_verts:
        if vcount >= MAX_VERTS:
            break
        rt.add_vertex((v[0] - cx) * scale, (v[1] - cy) * scale,
                      (v[2] - cz) * scale)
        vcount += 1
    ecount = 0
    for a, b, color in edge_specs:
        if ecount >= MAX_EDGES or a >= vcount or b >= vcount:
            break
        ci = rt.add_edge_color(color)
        rt.add_edge(a + 1, b + 1, ci)
        ecount += 1
    return {"verts": vcount, "edges": ecount}


def wire_3d(rt, source: str) -> dict:
    rt.mode = "3d"
    meshes = extract_three_meshes(source)
    src_meshes = len(meshes)
    if not meshes:
        meshes = extract_buffer_meshes(source)
    stats = normalize_scene(rt, meshes)
    if src_meshes == 0 and stats["verts"] == 8:
        stats["fallback"] = "demo cube"
    rt.report["meshes"] = stats
    # auto-spin if the code animates rotation
    if re.search(r"rotation\.\w+\s*\+=", source) or \
            re.search(r"\.rotate\w*\(", source):
        rt.AUTO3D = True
    return stats
