"""CSS subset engine: parse declarations, match selectors, cascade.

Supported: tag / .class / #id / descendant selectors, comma groups,
longhand + shorthand expansion (margin, padding, border, background),
px / em / rem / % lengths, hex / rgb() / named colors, @media/@keyframes
skipped. Everything else is ignored gracefully.
"""
from __future__ import annotations

import re

from .htmlparse import Node

NAMED_COLORS = {
    "black": "#000000", "white": "#ffffff", "red": "#ff0000",
    "green": "#008000", "lime": "#00ff00", "blue": "#0000ff",
    "yellow": "#ffff00", "cyan": "#00ffff", "aqua": "#00ffff",
    "magenta": "#ff00ff", "fuchsia": "#ff00ff", "gray": "#808080",
    "grey": "#808080", "silver": "#c0c0c0", "maroon": "#800000",
    "olive": "#808000", "purple": "#800080", "navy": "#000080",
    "teal": "#008080", "orange": "#ffa500", "pink": "#ffc0cb",
    "gold": "#ffd700", "coral": "#ff7f50", "tomato": "#ff6347",
    "lightgray": "#d3d3d3", "lightgrey": "#d3d3d3", "darkgray": "#a9a9a9",
    "darkgrey": "#a9a9a9", "beige": "#f5f5dc", "ivory": "#fffff0",
    "khaki": "#f0e68c", "lavender": "#e6e6fa", "salmon": "#fa8072",
    "tan": "#d2b48c", "violet": "#ee82ee", "indigo": "#4b0082",
    "transparent": "transparent", "none": "transparent",
}

DEFAULT_FONT_SIZE = 16.0

UA_RULES: list[tuple[str, str]] = [
    ("html", "background-color:#ffffff"),
    ("body", "margin:8px;color:#000000"),
    ("h1", "font-size:32px;font-weight:bold;margin:21.4px 0"),
    ("h2", "font-size:24px;font-weight:bold;margin:19.9px 0"),
    ("h3", "font-size:19px;font-weight:bold;margin:18.7px 0"),
    ("h4", "font-size:16px;font-weight:bold;margin:21.4px 0"),
    ("h5", "font-size:13px;font-weight:bold;margin:22.2px 0"),
    ("h6", "font-size:11px;font-weight:bold;margin:24.5px 0"),
    ("p", "margin:16px 0"),
    ("blockquote", "margin:16px 40px"),
    ("ul", "margin:16px 0;padding-left:40px"),
    ("ol", "margin:16px 0;padding-left:40px"),
    ("li", "margin:0 0 4px 18px"),
    ("pre", "margin:13px 0"),
    ("hr", "margin:8px 0;border-top:1px solid #808080"),
    ("button", "background-color:#efefef;border:1px solid #767676;"
               "padding:2px 6px;color:#000000"),
    ("a", "color:#0000ee;text-decoration:underline"),
    ("b,strong", "font-weight:bold"),
    ("i,em,cite,var", "font-style:italic"),
    ("small", "font-size:13px"),
    ("big", "font-size:19px"),
    ("code,kbd,samp,tt", "font-size:14px"),
    ("th", "font-weight:bold;padding:2px"),
    ("td", "padding:2px"),
]


def parse_color(value: str) -> str | None:
    v = value.strip().lower()
    if v in NAMED_COLORS:
        return NAMED_COLORS[v]
    if v.startswith("#"):
        h = v[1:]
        if re.fullmatch(r"[0-9a-f]{3}", h):
            return "#" + "".join(c * 2 for c in h)
        if re.fullmatch(r"[0-9a-f]{6}", h):
            return "#" + h
        if re.fullmatch(r"[0-9a-f]{8}", h):
            return "#" + h[:6]
        return None
    m = re.match(r"rgba?\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)", v)
    if m:
        return "#%02x%02x%02x" % (int(m.group(1)), int(m.group(2)),
                                  int(m.group(3)))
    return None


def parse_length(value: str):
    """Return (number, unit) or None."""
    v = value.strip()
    m = re.fullmatch(r"(-?\d*\.?\d+)\s*(px|em|rem|pt|%|vw|vh)?", v)
    if not m:
        return None
    unit = m.group(2) or "px"
    return float(m.group(1)), unit


def parse_declarations(text: str) -> dict[str, str]:
    decls: dict[str, str] = {}
    for part in text.split(";"):
        if ":" not in part:
            continue
        prop, val = part.split(":", 1)
        prop = prop.strip().lower()
        val = val.strip()
        if prop and val:
            decls[prop] = val
    return decls


def expand_shorthands(decls: dict[str, str]) -> dict[str, str]:
    out: dict[str, str] = {}
    for prop, val in decls.items():
        if prop in ("margin", "padding"):
            parts = val.split()
            if len(parts) == 1:
                parts = parts * 4
            elif len(parts) == 2:
                parts = [parts[0], parts[1], parts[0], parts[1]]
            elif len(parts) == 3:
                parts = [parts[0], parts[1], parts[2], parts[1]]
            sides = ["top", "right", "bottom", "left"]
            for side, p in zip(sides, parts):
                out["%s-%s" % (prop, side)] = p
        elif prop == "border":
            parts = val.split()
            width = next((p for p in parts if parse_length(p) and
                          "%" not in p and "em" not in p), "1px")
            color = next((parse_color(p) for p in parts
                          if parse_color(p) and p != "none"), "#000000")
            out["border-width"] = width if width != "0" else "0px"
            if color:
                out["border-color"] = color
            out["border-style"] = "solid" if "none" not in parts else "none"
        elif prop == "border-top":
            out["border-width-top"], out["border-color-top"] = \
                _border_side(val)
        elif prop == "border-bottom":
            out["border-width-bottom"], out["border-color-bottom"] = \
                _border_side(val)
        elif prop in ("background", "background-color"):
            c = parse_color(val)
            if c:
                out["background-color"] = c
        elif prop == "font":
            m = re.search(r"(\d+(?:\.\d+)?)\s*(px|pt|em)?", val)
            if m:
                out["font-size"] = m.group(1) + (m.group(2) or "px")
            fam = val.split()[-1] if val.split() else ""
            for w in ("bold", "normal"):
                if w in val:
                    out["font-weight"] = w
            if fam:
                out["font-family"] = fam
        else:
            out[prop] = val
    return out


def _border_side(val: str) -> tuple[str, str]:
    parts = val.split()
    width = next((p for p in parts if parse_length(p)), "1px")
    color = next((parse_color(p) for p in parts if parse_color(p)), "#000000")
    return width, color


class Rule:
    __slots__ = ("selector", "parts", "decls", "specificity")

    def __init__(self, selector: str, decls: dict[str, str]):
        self.selector = selector
        self.parts = [tuple(p.strip() for p in sel.split()) if sel.strip()
                      else ("*",)
                      for sel in selector.split(",")]
        self.decls = decls
        self.specificity = self._spec()

    def _spec(self) -> tuple[int, int, int]:
        best = (0, 0, 0)
        for chain in self.parts:
            ids = sum(1 for c in chain if c.startswith("#"))
            classes = sum(1 for c in chain if c.startswith("."))
            tags = sum(1 for c in chain
                       if c and not c.startswith(("#", ".", "*")))
            best = max(best, (ids, classes, tags))
        return best


def _matches_simple(node: Node, simple: str) -> bool:
    if simple == "*":
        return True
    if simple.startswith("#"):
        return node.attrs.get("id") == simple[1:]
    if simple.startswith("."):
        return simple[1:] in node.classes()
    return node.tag == simple.lower()


def _matches_chain(node: Node, chain: tuple[str, ...]) -> bool:
    if not _matches_simple(node, chain[-1]):
        return False
    rest = chain[:-1]
    ancestors = []
    p = node.parent
    while p is not None and p.tag != "#root":
        ancestors.append(p)
        p = p.parent
    if not rest:
        return True
    # match rest as descendant sequence (greedy right-to-left)
    def match_from(idx: int, ai: int) -> bool:
        if idx < 0:
            return True
        for a in range(ai, len(ancestors)):
            if _matches_simple(ancestors[a], rest[idx]):
                if match_from(idx - 1, a + 1):
                    return True
        return False
    return match_from(len(rest) - 1, 0)


class Stylesheet:
    def __init__(self):
        self.rules: list[Rule] = []

    def add_css(self, text: str) -> None:
        text = re.sub(r"/\*.*?\*/", "", text, flags=re.S)
        # skip at-rules (media/keyframes/font-face)
        pos = 0
        for m in re.finditer(r"([^{}]+)\{([^{}]*)\}", text):
            sel, body = m.group(1).strip(), m.group(2)
            if sel.startswith("@") or "{" in body:
                continue
            if not sel:
                continue
            self.rules.append(Rule(sel, expand_shorthands(parse_declarations(body))))
        del pos

    def matching(self, node: Node) -> list[dict[str, str]]:
        hits = []
        for rule in sorted(self.rules, key=lambda r: r.specificity):
            for chain in rule.parts:
                if _matches_chain(node, chain):
                    hits.append(rule.decls)
                    break
        return hits


def build_stylesheet(root: Node) -> Stylesheet:
    sheet = Stylesheet()
    for sel, decls in UA_RULES:
        sheet.rules.append(Rule(sel, expand_shorthands(parse_declarations(decls))))
    for style in root.find_all("style"):
        sheet.add_css(style.text or "")
    return sheet


def compute_styles(root: Node, sheet: Stylesheet) -> dict[int, dict]:
    """Return computed style dict per node id()."""
    styles: dict[int, dict] = {}

    def visit(node: Node, inherited: dict) -> dict:
        if node.tag == "#text":
            styles[id(node)] = dict(inherited)
            return inherited
        base = dict(inherited)
        for decls in sheet.matching(node):
            base.update(decls)
        inline = parse_declarations(node.attr_style())
        base.update(expand_shorthands(inline))
        st = normalize(base, inherited)
        styles[id(node)] = st
        for c in node.children:
            visit(c, inheritable(st))
        return st

    top = {
        "color": "#000000",
        "font-size": str(DEFAULT_FONT_SIZE) + "px",
        "font-weight": "normal",
        "font-style": "normal",
        "text-align": "left",
        "background-color": "transparent",
        "display": "inline",
        "text-decoration": "none",
    }
    visit(root, top)
    return styles


def inheritable(st: dict) -> dict:
    return {k: st[k] for k in
            ("color", "font-size", "font-weight", "font-style",
             "text-align", "text-decoration") if k in st}


def _resolve_len(length: str, parent_font: float) -> tuple[float, str] | None:
    parsed = parse_length(length)
    if parsed is None:
        return None
    v, unit = parsed
    if unit == "px":
        return v, "px"
    if unit == "em":
        return v * parent_font, "px"
    if unit == "rem":
        return v * DEFAULT_FONT_SIZE, "px"
    if unit == "pt":
        return v * 96.0 / 72.0, "px"
    return v, unit


def normalize(decls: dict, inherited: dict) -> dict:
    fs = inherited.get("font-size", DEFAULT_FONT_SIZE)
    if isinstance(fs, (int, float)):
        parent_font = float(fs)
    else:
        parsed = parse_length(fs)
        parent_font = parsed[0] if parsed else DEFAULT_FONT_SIZE
    st: dict[str, object] = {}
    tag = decls.get("__tag", "")

    st["display"] = decls.get("display", "")
    st["position"] = decls.get("position", "static")
    st["color"] = decls.get("color", inherited.get("color", "#000000"))
    fs = decls.get("font-size", inherited.get("font-size", "16px"))
    if isinstance(fs, (int, float)):
        st["font-size"] = float(fs)
    else:
        resolved = _resolve_len(fs, parent_font)
        st["font-size"] = resolved[0] if resolved else DEFAULT_FONT_SIZE
    st["font-weight"] = decls.get("font-weight", "normal")
    st["font-style"] = decls.get("font-style", "normal")
    st["text-align"] = decls.get("text-align",
                                 inherited.get("text-align", "left"))
    st["text-decoration"] = decls.get("text-decoration",
                                      inherited.get("text-decoration", "none"))
    bg = decls.get("background-color", "transparent")
    st["background-color"] = parse_color(bg) or "transparent"

    for prop in ("margin-top", "margin-right", "margin-bottom", "margin-left",
                 "padding-top", "padding-right", "padding-bottom",
                 "padding-left"):
        raw = decls.get(prop, "0px")
        r = _resolve_len(raw, st["font-size"])
        st[prop] = r[0] if r and r[1] == "px" else 0.0
    for prop in ("width", "height", "left", "top", "right", "bottom"):
        r = _resolve_len(decls.get(prop, "auto"), st["font-size"])
        st[prop] = r if r else ("auto", "auto")
    for prop, default in (("border-width", "0px"),):
        r = _resolve_len(decls.get(prop, default), st["font-size"])
        st[prop] = r[0] if r else 0.0
    st["border-color"] = decls.get("border-color", st["color"])
    st["border-style"] = decls.get("border-style", "solid")
    for side in ("top", "right", "bottom", "left"):
        r = _resolve_len(decls.get("border-width-" + side, ""), st["font-size"])
        st["border-width-" + side] = r[0] if r else None
        st["border-color-" + side] = decls.get("border-color-" + side,
                                               st["border-color"])
    st["z-index"] = 0
    try:
        st["z-index"] = int(decls.get("z-index", 0))
    except (TypeError, ValueError):
        pass
    return st


def display_of(node: Node, styles: dict[int, dict]) -> str:
    if node.tag == "#text":
        return "text"
    st = styles.get(id(node), {})
    d = st.get("display", "")
    if d in ("none",):
        return "none"
    if d:
        return d
    from .htmlparse import DEFAULT_DISPLAY
    return DEFAULT_DISPLAY.get(node.tag, "block")
