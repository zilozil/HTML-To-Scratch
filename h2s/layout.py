"""Box layout engine: block flow, inline flow with word wrap, basic flex,
absolute positioning. Produces a paintable box tree with absolute pixel
coordinates (origin: top-left of the page, y grows downward).
"""
from __future__ import annotations

from .css import parse_length
from .font import CHAR_ADVANCE
from .htmlparse import Node

PAGE_W_DEFAULT = 480


class Run:
    __slots__ = ("text", "x", "y", "size", "color", "bold", "underline",
                 "italic")

    def __init__(self, text, x, y, size, color, bold=False,
                 underline=False, italic=False):
        self.text = text
        self.x = x
        self.y = y
        self.size = size
        self.color = color
        self.bold = bold
        self.underline = underline
        self.italic = italic


class Box:
    __slots__ = ("node", "style", "x", "y", "w", "h", "children", "runs")

    def __init__(self, node, style, x, y, w, h):
        self.node = node
        self.style = style
        self.x = x
        self.y = y
        self.w = w
        self.h = h
        self.children: list[Box] = []
        self.runs: list[Run] = []


def text_width(s: str, size: float) -> float:
    return len(s) * CHAR_ADVANCE * size


def resolve_width(spec, containing_w: float, auto_w: float | None = None):
    if spec is None or spec == ("auto", "auto") or spec[0] == "auto":
        return None
    v, unit = spec
    if unit == "%":
        return containing_w * v / 100.0
    return v


def margins(style) -> tuple[float, float, float, float]:
    return (style.get("margin-top", 0), style.get("margin-right", 0),
            style.get("margin-bottom", 0), style.get("margin-left", 0))


class Layout:
    def __init__(self, root: Node, styles: dict[int, dict],
                 page_w: float = PAGE_W_DEFAULT):
        self.root = root
        self.styles = styles
        self.page_w = page_w
        self.page_h = 360.0
        self.boxes: list[Box] = []

    def style_of(self, node: Node) -> dict:
        return self.styles[id(node)]

    def layout(self) -> list[Box]:
        html = self.root.find_all("html")
        body = self.root.find_all("body")
        container = body[0] if body else (html[0] if html else self.root)
        body_style = dict(self.style_of(container))
        body_style.setdefault("display", "block")
        page_w = self.page_w
        bg = body_style.get("background-color", "#ffffff")
        if bg in ("transparent", None):
            for n in self.root.find_all("html"):
                bg = self.style_of(n).get("background-color", bg)
                if bg != "transparent":
                    break
        box = self.layout_block(container, body_style, 0, 0, page_w, top=True)
        box.w = page_w
        self.page_h = max(box.h, 360.0)
        self.boxes = [box]
        return self.boxes

    # ------------------------------------------------------------------

    def is_inline(self, node: Node) -> bool:
        if node.tag == "#text":
            return True
        st = self.style_of(node)
        d = st.get("display", "")
        if d:
            return d in ("inline", "inline-block")
        from .htmlparse import DEFAULT_DISPLAY
        return DEFAULT_DISPLAY.get(node.tag, "block") in ("inline",)

    def layout_block(self, node: Node, style: dict, x: float, y: float,
                     width: float, top: bool = False) -> Box:
        """Lay out a block container; returns its box (border box)."""
        mt, mr, mb, ml = margins(style)
        border = style.get("border-width", 0) or 0
        pt = style.get("padding-top", 0)
        pr = style.get("padding-right", 0)
        pb = style.get("padding-bottom", 0)
        pl = style.get("padding-left", 0)
        content_w = width - ml - mr - 2 * border - pl - pr
        spec = style.get("width", ("auto", "auto"))
        w_res = resolve_width(spec, width)
        if w_res is not None:
            content_w = w_res - 2 * border - pl - pr
        if content_w < 0:
            content_w = 0

        # split children into block-level and inline-level flows
        blocks: list[Node] = []
        inlines: list[Node] = []
        for c in node.children:
            if c.tag == "#text" and c.text.strip() == "":
                continue
            if self.display_of_node(c) == "none":
                continue
            (inlines if self.is_inline(c) else blocks).append(c)

        cursor_y = y + mt + border + pt
        box = Box(node, style, x + ml, y + mt, width - ml - mr, 0)
        content_x = x + ml + border + pl

        h_abs = 0.0
        positioned = []

        if inlines:
            line_h, inline_h = self.layout_inline_flow(
                inlines, box, content_x, cursor_y, content_w,
                style.get("text-align", "left"))
            cursor_y += inline_h
            if blocks:
                cursor_y += line_h * 0.25
        if node.tag in ("ul", "ol"):
            cursor_y += 4

        for c in blocks:
            cst = self.style_of(c)
            if cst.get("position") == "absolute":
                positioned.append(c)
                continue
            if cst.get("display") == "flex":
                child = self.layout_flex(c, cst, content_x, cursor_y, content_w)
            else:
                child = self.layout_child_block(c, cst, content_x, cursor_y,
                                                content_w)
            box.children.append(child)
            cursor_y = max(cursor_y, child.y + child.h) + margins(cst)[2]

        h_spec = style.get("height", ("auto", "auto"))
        h_res = resolve_width(h_spec, width)
        inner_h = cursor_y - (y + mt + border + pt) + pb
        total_h = inner_h + 2 * border
        if h_res is not None:
            total_h = h_res

        box.x = x + ml
        box.y = y + mt
        box.w = width - ml - mr
        box.h = total_h + (mb if not top else 0)
        for c in positioned:
            self.layout_absolute(c, box)
        return box

    def layout_child_block(self, node, style, x, y, width) -> Box:
        tag = node.tag
        if tag == "canvas":
            return self.layout_canvas(node, style, x, y, width)
        if tag == "img":
            return self.layout_img(node, style, x, y, width)
        if tag in ("h1", "h2", "h3", "h4", "h5", "h6", "p"):
            return self.layout_block(node, style, x, y, width)
        return self.layout_block(node, style, x, y, width)

    def display_of_node(self, node: Node) -> str:
        if node.tag == "#text":
            return "text"
        st = self.style_of(node)
        d = st.get("display", "")
        if d == "none":
            return "none"
        from .htmlparse import DEFAULT_DISPLAY
        return d or DEFAULT_DISPLAY.get(node.tag, "block")

    # ------------------------------------------------------------------

    def layout_inline_flow(self, nodes: list[Node], parent_box: Box,
                           x: float, y: float, width: float,
                           align: str) -> tuple[float, float]:
        """Lay a sequence of inline nodes into wrapped lines.

        Returns (line_height, total_height).
        """
        words: list[tuple[str, dict, Node | None]] = []
        atomic: list = []
        for n in nodes:
            st = self.style_of(n)
            if n.tag == "#text":
                for w in n.text.split():
                    words.append((w, st, None))
                words.append((" ", st, None))
            elif self.display_of_node(n) == "inline-block" or n.tag in (
                    "button", "img", "input"):
                atomic.append((n, st))
                words.append(("\x00", st, n))
            else:
                for c in n.children:
                    if c.tag == "#text":
                        for w in c.text.split():
                            words.append((w, self.style_of(n), n))
                        words.append((" ", self.style_of(n), n))
                    elif c.tag in ("br",):
                        words.append(("\n", self.style_of(n), None))
                    else:
                        for w in c.all_text().split():
                            words.append((w, self.style_of(n), c))

        line_height = 1.3
        size = 16.0
        lines: list[list] = []
        cur: list = []
        cur_w = 0.0
        for text, st, owner in words:
            if text == "\x00":
                w = self.atomic_width(owner, st, width)
                size = max(size, st["font-size"])
            elif text == "\n":
                lines.append(cur)
                cur = []
                cur_w = 0.0
                continue
            else:
                size = max(size, st["font-size"])
                w = text_width(text, st["font-size"])
            if text != " " and cur_w + w > width and cur:
                lines.append(cur)
                cur = []
                cur_w = 0.0
            if text == " " and not cur:
                continue
            cur.append((text, st, owner, w))
            cur_w += w + text_width(" ", st["font-size"])
        if cur:
            lines.append(cur)
        if not lines:
            lines = [[]]

        max_line_h = 0.0
        ly = y
        for line in lines:
            lh = 0.0
            for text, st, owner, w in line:
                lh = max(lh, st["font-size"] * line_height)
            lh = max(lh, size * line_height)
            lw = sum(w for *_, w in line)
            lx = x
            if align == "center":
                lx = x + max(0, (width - lw) / 2)
            elif align == "right":
                lx = x + max(0, width - lw)
            for text, st, owner, w in line:
                if text == "\x00":
                    ab = self.layout_atomic(owner, st, lx, ly, lh)
                    parent_box.runs.append(
                        Run("\x00", lx, ly, st["font-size"], st["color"]))
                    parent_box.children.append(ab)
                    lx += ab.w + text_width(" ", st["font-size"])
                else:
                    parent_box.runs.append(
                        Run(text, lx, ly, st["font-size"], st["color"],
                            bold=st.get("font-weight") == "bold",
                            underline=st.get("text-decoration") == "underline",
                            italic=st.get("font-style") == "italic"))
                    lx += w + text_width(" ", st["font-size"])
            ly += lh
            max_line_h = max(max_line_h, lh)
        return max_line_h, ly - y

    def atomic_width(self, node: Node, style: dict, width: float) -> float:
        if node.tag == "img":
            spec = style.get("width", ("auto", "auto"))
            w = resolve_width(spec, width)
            return w if w else 100.0
        if node.tag == "input":
            return 120.0
        size = style["font-size"]
        pl = style.get("padding-left", 0)
        pr = style.get("padding-right", 0)
        border = style.get("border-width", 0) or 0
        txt = node.all_text()
        return text_width(txt, size) + pl + pr + 2 * border + 8

    def layout_atomic(self, node: Node, style: dict, x: float, y: float,
                      line_h: float) -> Box:
        if node.tag == "img":
            w = style.get("width", ("auto", "auto"))
            ww = resolve_width(w, 480) or 100.0
            hs = style.get("height", ("auto", "auto"))
            hh = resolve_width(hs, 360) or max(60.0, ww * 0.6)
            return Box(node, style, x, y, ww, hh)
        if node.tag == "input":
            return Box(node, style, x, y + (line_h - 22) / 2, 120, 22)
        size = style["font-size"]
        pl = style.get("padding-left", 0)
        pr = style.get("padding-right", 0)
        ptop = style.get("padding-top", 0)
        pbot = style.get("padding-bottom", 0)
        border = style.get("border-width", 0) or 0
        txt = node.all_text()
        w = text_width(txt, size) + pl + pr + 2 * border + 8
        h = size * 1.3 + ptop + pbot + 2 * border
        box = Box(node, style, x, y + (line_h - h) / 2, w, h)
        self.layout_block(node, dict(style, display="block"), x, box.y, w)
        return box

    # ------------------------------------------------------------------

    def layout_flex(self, node: Node, style: dict, x: float, y: float,
                    width: float) -> Box:
        spec = style.get("height", ("auto", "auto"))
        h = resolve_width(spec, 360)
        border = style.get("border-width", 0) or 0
        pl = style.get("padding-left", 0)
        pr = style.get("padding-right", 0)
        pt = style.get("padding-top", 0)
        inner_w = width - pl - pr - 2 * border
        inner_h = (h - pt) if h else 0
        kids = [c for c in node.children
                if c.tag != "#text" and self.display_of_node(c) != "none"]
        justify = style.get("justify-content", "flex-start")
        gap = 8.0
        widths = []
        for c in kids:
            cst = self.style_of(c)
            wspec = cst.get("width", ("auto", "auto"))
            wv = resolve_width(wspec, inner_w)
            if wv is None:
                if c.tag == "#text":
                    wv = text_width(c.text, cst["font-size"])
                else:
                    wv = text_width(c.all_text(), cst["font-size"]) + 12
            wv = min(wv, inner_w)
            widths.append(wv)
        total = sum(widths) + gap * (len(kids) - 1 if kids else 0)
        if justify == "center":
            cx = x + pl + max(0, (inner_w - total) / 2)
        elif justify in ("flex-end", "end"):
            cx = x + pl + max(0, inner_w - total)
        elif justify in ("space-between", "space-around"):
            cx = x + pl
            gap = max(gap, (inner_w - sum(widths)) / max(1, len(kids) - 1)) \
                if len(kids) > 1 else gap
        else:
            cx = x + pl
        cy = y + (style.get("padding-top", 0))
        box = Box(node, style, x, y, width, (h if h else 0) or 1)
        used_h = 0.0
        for c, wv in zip(kids, widths):
            cst = self.style_of(c)
            if cst.get("display") == "flex":
                child = self.layout_flex(c, cst, cx, cy, wv)
            else:
                child = self.layout_child_block(c, cst, cx, cy, wv)
            box.children.append(child)
            used_h = max(used_h, child.h)
            cx += wv + gap
        box.h = h if h else used_h + pt
        return box

    # ------------------------------------------------------------------

    def layout_canvas(self, node: Node, style: dict, x: float, y: float,
                      width: float) -> Box:
        try:
            aw = float(node.attrs.get("width", 300))
            ah = float(node.attrs.get("height", 150))
        except ValueError:
            aw, ah = 300.0, 150.0
        w = resolve_width(style.get("width", ("auto", "auto")), width)
        h = resolve_width(style.get("height", ("auto", "auto")), 360)
        bw = w if w else aw
        bh = h if h else ah
        return Box(node, style, x, y, bw, bh)

    def layout_img(self, node: Node, style: dict, x: float, y: float,
                   width: float) -> Box:
        w = resolve_width(style.get("width", ("auto", "auto")), width) or 100
        h = resolve_width(style.get("height", ("auto", "auto")), 360) or 60
        return Box(node, style, x, y, w, h)

    # ------------------------------------------------------------------

    def layout_absolute(self, node: Node, parent_box: Box) -> Box:
        style = self.style_of(node)
        x = parent_box.x
        y = parent_box.y
        left = style.get("left", ("auto", "auto"))
        top = style.get("top", ("auto", "auto"))
        right = style.get("right", ("auto", "auto"))
        bottom = style.get("bottom", ("auto", "auto"))
        lx = resolve_width(left, parent_box.w)
        ty = resolve_width(top, parent_box.h)
        rx = resolve_width(right, parent_box.w)
        by = resolve_width(bottom, parent_box.h)
        w = resolve_width(style.get("width", ("auto", "auto")), parent_box.w) \
            or (parent_box.w - (lx or 0) - (rx or 0))
        if lx is not None:
            x = parent_box.x + lx
        elif rx is not None:
            x = parent_box.x + parent_box.w - rx - w
        if node.tag == "canvas":
            box = self.layout_canvas(node, style, x, ty or y, w)
        else:
            box = self.layout_block(node, style, x, ty or y, w)
        box.x = x
        box.y = ty or y
        return box
