"""Flatten the layout box tree into the runtime's pen draw lists."""
from __future__ import annotations

from .htmlparse import Node
from .layout import Box, Run, text_width
from .render import Runtime


def index_elements(root: Node) -> tuple[dict, dict, dict, dict]:
    """Assign 1-based document-order indices to every element."""
    elem_index: dict[int, int] = {}
    id_map: dict[str, Node] = {}
    class_map: dict[str, list] = {}
    tag_map: dict[str, list] = {}
    n = 0
    for node in root.walk():
        if node.tag == "#text":
            continue
        n += 1
        elem_index[id(node)] = n
        node_id = node.attrs.get("id")
        if node_id:
            id_map.setdefault(node_id, node)
        for cls in node.classes():
            class_map.setdefault(cls, []).append(node)
        tag_map.setdefault(node.tag, []).append(node)
    return elem_index, id_map, class_map, tag_map


def flatten(rt: Runtime, boxes: list[Box], page_w: float, page_h: float,
            styles: dict, page_bg: str, elem_index: dict) -> None:
    rt.page_bg = page_bg
    rt.add_entry(1, 0, 0, page_w, page_h, page_bg)
    for box in boxes:
        _walk(rt, box, styles, elem_index)


def _walk(rt: Runtime, box: Box, styles: dict, elem_index: dict):
    node = box.node
    eidx = elem_index.get(id(node))
    if eidx is not None:
        rt.begin_element(eidx)
    st = box.style
    x, y, w, h = box.x, box.y, box.w, box.h

    bg = st.get("background-color", "transparent")
    if node.tag in ("input", "select", "textarea"):
        bg = bg if bg != "transparent" else "#ffffff"
    if bg and bg != "transparent" and w > 0 and h > 0:
        rt.add_entry(1, x, y, w, h, bg)

    border_w = st.get("border-width", 0) or 0
    if border_w and st.get("border-style", "solid") != "none":
        rt.add_entry(2, x, y, w, h, st.get("border-color", "#000000"),
                     st.get("border-color", "#000000"), border_w)
    if node.tag == "hr":
        bw = st.get("border-width-top") or 1
        rt.add_entry(3, x, y, w, y + bw,
                     st.get("border-color-top", "#808080"),
                     st.get("border-color-top", "#808080"), bw)

    if node.tag == "canvas":
        try:
            attr_w = float(node.attrs.get("width", 300) or 300)
            attr_h = float(node.attrs.get("height", 150) or 150)
        except ValueError:
            attr_w, attr_h = 300.0, 150.0
        if eidx is not None:
            s = (box.w / attr_w) if attr_w else 1.0
            s = max(0.05, min(s, 8.0))
            rt.canvases[eidx] = {"ox": box.x, "oy": box.y, "s": s,
                                 "w": box.w, "h": box.h,
                                 "attr_w": attr_w, "attr_h": attr_h}
    elif node.tag == "img":
        rt.add_entry(2, x, y, w, h, "#888888", "#888888", 1)
        rt.add_entry(3, x, y, x + w, y + h, "#888888", "#888888", 1)
        rt.add_entry(3, x + w, y, x, y + h, "#888888", "#888888", 1)
    elif node.tag == "li":
        rt.add_entry(5, x - 2, y + 2, 0, 0, "#444444", "#444444",
                     st.get("font-size", 16), "\u2022")

    for child in box.children:
        _walk(rt, child, styles, elem_index)

    for run in box.runs:
        _paint_run(rt, run, eidx)

    if eidx is not None:
        rt.elem_box.setdefault(eidx, (x, y, w, h))
        rt.end_element(eidx)


def _paint_run(rt: Runtime, run: Run, eidx: int | None):
    if run.text == "\x00":
        return
    w = text_width(run.text, run.size)
    rt.add_entry(5, run.x, run.y, 0, 0, run.color, run.color,
                 run.size, run.text)
    if run.bold:
        rt.add_entry(5, run.x + 1, run.y, 0, 0, run.color, run.color,
                     run.size, run.text)
    if run.underline:
        uy = run.y + run.size * 1.15
        rt.add_entry(3, run.x, uy, run.x + w, uy, run.color, run.color, 1)
