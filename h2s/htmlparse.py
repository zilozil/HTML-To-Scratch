"""Minimal but robust HTML5-ish DOM parser (stdlib html.parser)."""
from __future__ import annotations

from html import unescape
from html.parser import HTMLParser

VOID_TAGS = {
    "area", "base", "br", "col", "embed", "hr", "img", "input", "link",
    "meta", "param", "source", "track", "wbr",
}
RAW_TAGS = {"script", "style"}

BLOCK_TAGS = {
    "address", "article", "aside", "blockquote", "body", "canvas", "center",
    "dd", "div", "dl", "dt", "fieldset", "figcaption", "figure", "footer",
    "form", "h1", "h2", "h3", "h4", "h5", "h6", "header", "hr", "html",
    "li", "main", "nav", "ol", "p", "pre", "section", "table", "td", "th",
    "tr", "ul",
}

INLINE_TAGS = {
    "a", "abbr", "b", "bdi", "bdo", "big", "button", "cite", "code", "data",
    "em", "i", "img", "input", "kbd", "label", "map", "mark", "meter", "noscript",
    "object", "output", "picture", "progress", "q", "ruby", "s", "samp",
    "select", "small", "span", "strong", "sub", "sup", "time", "u", "var",
    "wbr", "br",
}

DEFAULT_DISPLAY = {t: "block" for t in BLOCK_TAGS}
DEFAULT_DISPLAY.update({t: "inline" for t in INLINE_TAGS})
DEFAULT_DISPLAY["li"] = "list-item"


class Node:
    __slots__ = ("tag", "attrs", "children", "parent", "text", "index")

    def __init__(self, tag: str, attrs: dict | None = None, text: str = ""):
        self.tag = tag  # lowercase tag name, "#text" or "#root"
        self.attrs = attrs or {}
        self.children: list[Node] = []
        self.parent: Node | None = None
        self.text = text
        self.index = 0

    def append(self, child: "Node") -> None:
        child.parent = self
        child.index = len(self.children)
        self.children.append(child)

    def walk(self):
        for c in self.children:
            yield c
            yield from c.walk()

    def find_all(self, tag: str) -> list["Node"]:
        return [n for n in self.walk() if n.tag == tag]

    def find_id(self, node_id: str) -> "Node | None":
        for n in self.walk():
            if n.attrs.get("id") == node_id:
                return n
        return None

    def classes(self) -> set[str]:
        return set((self.attrs.get("class") or "").split())

    def attr_style(self) -> str:
        return self.attrs.get("style") or ""

    def all_text(self) -> str:
        parts = []
        for c in self.children:
            if c.tag == "#text":
                parts.append(c.text)
            else:
                parts.append(c.all_text())
        return "".join(parts)


class _Parser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.root = Node("#root")
        self.stack = [self.root]
        self._raw_tag = None
        self._raw_buf = []

    def handle_starttag(self, tag, attrs):
        if self._raw_tag:
            return
        node = Node(tag, {k: (v if v is not None else "") for k, v in attrs})
        self.stack[-1].append(node)
        if tag in RAW_TAGS:
            self._raw_tag = tag
            self._raw_buf = []
        elif tag not in VOID_TAGS:
            self.stack.append(node)

    def handle_startendtag(self, tag, attrs):
        if self._raw_tag:
            return
        node = Node(tag, {k: (v if v is not None else "") for k, v in attrs})
        self.stack[-1].append(node)

    def handle_endtag(self, tag):
        if self._raw_tag == tag:
            text = unescape("".join(self._raw_buf))
            if self.stack[-1].children and self.stack[-1].children[-1].tag == tag:
                self.stack[-1].children[-1].text = text
            self._raw_tag = None
            return
        if self._raw_tag:
            return
        for i in range(len(self.stack) - 1, 0, -1):
            if self.stack[i].tag == tag:
                del self.stack[i:]
                return

    def handle_data(self, data):
        if self._raw_tag:
            self._raw_buf.append(data)
            return
        text = data
        if text.strip() == "" and "\n" in text:
            text = " "
        node = Node("#text", text=unescape(text))
        self.stack[-1].append(node)

    def close_all(self):
        while len(self.stack) > 1:
            self.stack.pop()


def parse_html(source: str) -> Node:
    parser = _Parser()
    parser.feed(source)
    parser.close()
    parser.close_all()
    # drop whitespace-only text nodes between blocks
    _clean(parser.root)
    return parser.root


def _clean(node: Node) -> None:
    keep = []
    for c in node.children:
        if c.tag == "#text" and c.text.strip() == "":
            continue
        keep.append(c)
    node.children = keep
    for c in node.children:
        _clean(c)
