"""html2scratch command line interface (Linux, Python 3 stdlib only)."""
from __future__ import annotations

import argparse
import json
import sys
import time

from .css import build_stylesheet, compute_styles, parse_color
from .flatten import flatten, index_elements
from .htmlparse import parse_html
from .js2scratch import JSCompiler
from .jsparse import JSSyntaxError, parse_js
from .layout import Layout
from .render import Runtime
from .scratch import ValidationError, validate_project
from .three_d import detect_3d, wire_3d


def gather_scripts(root) -> str:
    parts = []
    for script in root.find_all("script"):
        if script.attrs.get("src"):
            continue
        if script.text:
            parts.append(script.text)
    return "\n;\n".join(parts)


def build(source: str, mode: str = "auto", page_w: float = 480,
          verbose: bool = False) -> tuple[object, dict]:
    from .scratch import Project

    root = parse_html(source)
    sheet = build_stylesheet(root)
    styles = compute_styles(root, sheet)
    layout = Layout(root, styles, page_w=page_w)
    boxes = layout.layout()
    page_w = layout.page_w
    page_h = max(layout.page_h, 360.0)

    elem_index, id_map, class_map, tag_map = index_elements(root)
    js_source = gather_scripts(root)

    detected, score, reasons = detect_3d(source)
    if mode == "3d" or (mode == "auto" and detected):
        run_mode = "3d"
    else:
        run_mode = "2d"

    project = Project()
    rt = Runtime(project, page_w, page_h, mode=run_mode)
    bg = "#ffffff"
    for n in root.find_all("body"):
        c = styles.get(id(n), {}).get("background-color", "transparent")
        if c != "transparent":
            bg = c
    rt.page_bg = bg

    flatten(rt, boxes, page_w, page_h, styles, bg, elem_index)

    report = {
        "mode": run_mode,
        "elements": len(elem_index),
        "page": [round(page_w), round(page_h)],
        "primitives": rt.report["primitives"],
    }
    if run_mode == "3d":
        report["detection_score"] = score
        report["detection_reasons"] = reasons
        report["meshes"] = wire_3d(rt, js_source or source)

    rt.define_procs()

    js_warnings = []
    js_functions = 0
    init_chain = None
    if js_source.strip():
        try:
            ast = parse_js(js_source)
            comp = JSCompiler(rt, elem_index, id_map, class_map, tag_map, root=root)
            comp.compile_program(ast)
            js_warnings = comp.warnings
            js_functions = len(comp.proc_of_func)
            init_chain = comp.init_script
        except JSSyntaxError as exc:
            js_warnings.append("JS parse error (page runs without script): "
                               "%s" % exc)
    report["js_functions"] = js_functions
    report["frame_functions"] = list(rt.report.get("frame_fns", []))
    report["click_handlers"] = len(rt.click_procs)
    report["key_handlers"] = sorted(rt.key_procs.keys())
    all_warnings = js_warnings + rt.report.get("warnings", [])
    report["warnings"] = all_warnings

    rt.bake_lists()
    rt.main_scripts(init_chain)

    report["blocks"] = len(rt.sprite.blocks)
    return project, report


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(
        prog="html2scratch",
        description="Convert an HTML file into a pen-driven Scratch 3 "
                    "project (.sb3), with automatic 3D game mode.")
    ap.add_argument("input", help="input .html file")
    ap.add_argument("-o", "--output",
                    help="output .sb3 path (default: input name + .sb3)")
    ap.add_argument("--mode", choices=["auto", "2d", "3d"], default="auto",
                    help="force rendering mode (default: auto-detect 3D)")
    ap.add_argument("--width", type=float, default=480,
                    help="assumed page width in CSS px (default 480)")
    ap.add_argument("--report", action="store_true",
                    help="print the conversion report as JSON")
    ap.add_argument("--validate-only", action="store_true",
                    help="build in memory and validate, no file written")
    args = ap.parse_args(argv)

    try:
        with open(args.input, "r", encoding="utf-8", errors="replace") as f:
            source = f.read()
    except OSError as exc:
        print("error: cannot read %s: %s" % (args.input, exc),
              file=sys.stderr)
        return 2

    t0 = time.time()
    try:
        project, report = build(source, mode=args.mode, page_w=args.width)
    except ValidationError as exc:
        print("error: generated project failed validation: %s" % exc,
              file=sys.stderr)
        return 3
    errors = validate_project(project.to_dict())
    fatal = [e for e in errors if "missing block" in e or
             "orphan" in e or "mismatch" in e or "bad broadcast" in e or
             "missing arg" in e or "field" in e]
    if fatal:
        for e in fatal[:10]:
            print("validation: %s" % e, file=sys.stderr)
        print("error: %d structural problems" % len(fatal), file=sys.stderr)
        return 3
    if errors:
        for e in errors[:10]:
            print("note: %s" % e, file=sys.stderr)

    if not args.validate_only:
        out = args.output
        if not out:
            base = args.input
            out = (base[:-5] if base.lower().endswith(".html") else base) \
                + ".sb3"
        project.save(out)
        report["output"] = out
    report["elapsed_s"] = round(time.time() - t0, 2)

    if args.report:
        print(json.dumps(report, indent=2))
    else:
        print("mode=%s  elements=%d  primitives=%d  blocks=%d  "
              "click=%d  keys=%s"
              % (report["mode"], report["elements"], report["primitives"],
                 report["blocks"], report["click_handlers"],
                 ",".join(report["key_handlers"]) or "-"))
        if report["warnings"]:
            print("warnings (%d):" % len(report["warnings"]))
            for w in report["warnings"][:12]:
                print("  - %s" % w)
            if len(report["warnings"]) > 12:
                print("  ... %d more" % (len(report["warnings"]) - 12))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
