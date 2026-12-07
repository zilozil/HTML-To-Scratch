"""Built-in 5x7 vector stroke font, drawn entirely with the pen extension.

Glyphs are polylines on a 5x7 grid (x: 0..4, y: 0..6, y grows downward).
Lowercase letters render as small capitals. The font is compiled into flat
number lists (GNUM/GI/GC) that the generated Scratch runtime walks with
`item of list` blocks -- no string parsing at run time.
"""
from __future__ import annotations

# polylines: each glyph is a list of point-chains; chains are pen strokes
_GLYPHS: dict[str, list[str]] = {
    "A": ["0,6 2,0 4,6", "1,4 3,4"],
    "B": ["0,0 0,6", "0,0 3,0 4,1 4,2 3,3 0,3", "3,3 4,4 4,5 3,6 0,6"],
    "C": ["4,1 3,0 1,0 0,1 0,5 1,6 3,6 4,5"],
    "D": ["0,0 0,6", "0,0 3,0 4,2 4,4 3,6 0,6"],
    "E": ["4,0 0,0 0,6 4,6", "0,3 3,3"],
    "F": ["4,0 0,0 0,6", "0,3 3,3"],
    "G": ["4,1 3,0 1,0 0,1 0,5 1,6 3,6 4,5 4,4 2,4"],
    "H": ["0,0 0,6", "4,0 4,6", "0,3 4,3"],
    "I": ["2,0 2,6", "1,0 3,0", "1,6 3,6"],
    "J": ["3,0 3,5 2,6 1,6 0,5"],
    "K": ["0,0 0,6", "4,0 0,4", "2,3 4,6"],
    "L": ["0,0 0,6 4,6"],
    "M": ["0,6 0,0 2,3 4,0 4,6"],
    "N": ["0,6 0,0 4,6 4,0"],
    "O": ["1,0 3,0 4,1 4,5 3,6 1,6 0,5 0,1 1,0"],
    "P": ["0,6 0,0 3,0 4,1 4,2 3,3 0,3"],
    "Q": ["1,0 3,0 4,1 4,5 3,6 1,6 0,5 0,1 1,0", "2,4 4,6"],
    "R": ["0,6 0,0 3,0 4,1 4,2 3,3 0,3", "2,3 4,6"],
    "S": ["4,1 3,0 1,0 0,1 0,2 1,3 3,3 4,4 4,5 3,6 1,6 0,5"],
    "T": ["0,0 4,0", "2,0 2,6"],
    "U": ["0,0 0,5 1,6 3,6 4,5 4,0"],
    "V": ["0,0 2,6 4,0"],
    "W": ["0,0 1,6 2,3 3,6 4,0"],
    "X": ["0,0 4,6", "4,0 0,6"],
    "Y": ["0,0 2,3 4,0", "2,3 2,6"],
    "Z": ["0,0 4,0 0,6 4,6"],
    "0": ["1,0 3,0 4,1 4,5 3,6 1,6 0,5 0,1 1,0", "3,1 1,5"],
    "1": ["1,1 2,0 2,6", "1,6 3,6"],
    "2": ["0,1 1,0 3,0 4,1 4,2 0,6 4,6"],
    "3": ["0,0 3,0 4,1 4,2 3,3 1,3", "3,3 4,4 4,5 3,6 0,6"],
    "4": ["3,6 3,0 0,4 4,4"],
    "5": ["4,0 0,0 0,3 3,3 4,4 4,5 3,6 1,6 0,5"],
    "6": ["4,1 3,0 1,0 0,1 0,5 1,6 3,6 4,5 4,4 3,3 0,3"],
    "7": ["0,0 4,0 2,6"],
    "8": ["1,0 3,0 4,1 4,2 3,3 1,3 0,2 0,1 1,0",
          "1,3 0,4 0,5 1,6 3,6 4,5 4,4 3,3"],
    "9": ["0,5 1,6 3,6 4,5 4,1 3,0 1,0 0,1 0,2 1,3 4,3"],
    " ": [],
    "!": ["2,0 2,4", "2,6 2,6"],
    '"': ["1,0 1,2", "3,0 3,2"],
    "#": ["1,0 1,6", "3,0 3,6", "0,2 4,2", "0,4 4,4"],
    "$": ["2,0 2,6",
          "4,1 3,0 1,0 0,1 0,2 1,3 3,3 4,4 4,5 3,6 1,6 0,5"],
    "%": ["0,6 4,0", "1,1 1,1", "3,5 3,5"],
    "&": ["4,0 0,4", "0,4 1,6 2,5 0,1 1,0", "1,3 4,6"],
    "'": ["2,0 2,2"],
    "(": ["3,0 1,2 1,4 3,6"],
    ")": ["1,0 3,2 3,4 1,6"],
    "*": ["2,0 2,4", "0,1 4,3", "4,1 0,3"],
    "+": ["2,1 2,5", "0,3 4,3"],
    ",": ["2,4 1,6"],
    "-": ["0,3 4,3"],
    ".": ["2,6 2,6"],
    "/": ["4,0 0,6"],
    ":": ["2,2 2,2", "2,5 2,5"],
    ";": ["2,2 2,2", "2,4 1,6"],
    "<": ["3,1 1,3 3,5"],
    "=": ["0,2 4,2", "0,4 4,4"],
    ">": ["1,1 3,3 1,5"],
    "?": ["0,1 1,0 3,0 4,1 4,2 3,3 2,3 2,4", "2,6 2,6"],
    "@": ["3,2 1,2 1,4 3,4 3,2", "3,4 3,5 2,6 1,6"],
    "[": ["3,0 1,0 1,6 3,6"],
    "\\": ["0,0 4,6"],
    "]": ["1,0 3,0 3,6 1,6"],
    "^": ["1,2 2,0 3,2"],
    "_": ["0,6 4,6"],
    "`": ["2,0 1,2"],
    "{": ["3,0 2,0 2,6 3,6", "2,3 1,3"],
    "|": ["2,0 2,6"],
    "}": ["1,0 2,0 2,6 1,6", "2,3 3,3"],
    "~": ["0,4 1,3 2,4 3,5 4,4"],
}

CHARSET = "".join(chr(c) for c in range(32, 127))


def glyph_segments(ch: str) -> list[tuple[int, int, int, int]]:
    """Return pen segments (x1,y1,x2,y2) in font-grid units for one char."""
    up = ch.upper()
    spec = _GLYPHS.get(up)
    if spec is None:
        spec = _GLYPHS.get("?")
    segs = []
    for chain in spec:
        pts = [tuple(int(v) for v in p.split(",")) for p in chain.split()]
        for a, b in zip(pts, pts[1:]):
            segs.append((a[0], a[1], b[0], b[1]))
    return segs


def build_font_tables() -> dict[str, list]:
    """Compile the font into Scratch-friendly flat lists."""
    gnum: list[str] = []
    gi: list[str] = []
    gc: list[str] = []
    for code in range(32, 127):
        segs = glyph_segments(chr(code))
        if not segs:
            gi.append("0")
            gc.append("0")
            continue
        gi.append(str(len(gnum) + 1))
        gc.append(str(len(segs)))
        for x1, y1, x2, y2 in segs:
            gnum.extend([str(x1), str(y1), str(x2), str(y2)])
    return {"CHARSET": CHARSET, "GNUM": gnum, "GI": gi, "GC": gc}


# monospace advance (in em units) used by the layout engine for measuring
CHAR_ADVANCE = 0.62
