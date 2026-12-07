"""Pen-driven runtime code generation.

Builds the static scene (draw lists), the runtime custom blocks (draw
primitives, redraw loop, DOM mutators, canvas ops, 3D renderer) and the
main loop scripts. Every pixel of output is produced by the pen extension;
sprites carry only a blank costume.
"""
from __future__ import annotations

from .font import CHAR_ADVANCE, build_font_tables
from .scratch import CodeGen, Project, Script, num, stri


def N(x) -> list:
    return num(x)


def S(x) -> list:
    return stri(x)


_SCRATCH_TO_JS = {
    "left arrow": "ArrowLeft", "right arrow": "ArrowRight",
    "up arrow": "ArrowUp", "down arrow": "ArrowDown",
    "space": " ", "enter": "Enter", "esc": "Escape",
    "tab": "Tab", "shift": "Shift", "control": "Control",
    "backspace": "Backspace", "delete": "Delete",
}


class Runtime:
    """Owns the generated project: Stage (data) + one h2s sprite (code)."""

    def __init__(self, project: Project, page_w: float, page_h: float,
                 mode: str = "2d"):
        self.project = project
        self.stage = project.new_target("Stage", is_stage=True)
        self.sprite = project.new_target("h2s")
        self.sprite.visible = True
        self.cg = CodeGen(self.sprite)
        self.page_w = page_w
        self.page_h = page_h
        self.mode = mode
        self.scene: list[tuple] = []
        self.click_regions: list[tuple] = []  # (x1,y1,x2,y2, broadcast_name)
        self.elem_box: dict[int, tuple] = {}
        self.es: dict[int, int] = {}
        self.ee: dict[int, int] = {}
        self.canvases: dict[int, dict] = {}
        self.frame_procs: list[str] = []      # proccodes to run each frame
        self.click_procs: dict[str, str] = {} # broadcast name -> proccode
        self.key_procs: dict[str, str] = {}   # scratch key -> proccode
        self.report: dict = {"primitives": 0, "warnings": []}
        self.verts: list[tuple] = []
        self.edges: list[tuple] = []
        self.edge_colors: list[str] = []
        self._procs_defined = False

    # -- mapping helpers ----------------------------------------------------

    def fit_scale(self) -> float:
        sc = min(480.0 / max(self.page_w, 1.0),
                 356.0 / max(self.page_h, 1.0))
        return max(0.05, min(sc, 2.0))

    # -- scene data ---------------------------------------------------------

    def add_entry(self, etype: int, x, y, w, h, c1="#000000", c2="#000000",
                  size=1, text=""):
        self.scene.append((etype, round(float(x), 2), round(float(y), 2),
                           round(float(w), 2), round(float(h), 2),
                           c1, c2, size, text))
        self.report["primitives"] += 1

    def begin_element(self, eidx: int):
        self.es[eidx] = len(self.scene) + 1

    def end_element(self, eidx: int):
        start = self.es.get(eidx, len(self.scene) + 1)
        self.ee[eidx] = len(self.scene) if len(self.scene) >= start else 0

    # -- baking -------------------------------------------------------------

    def bake_lists(self):
        st = self.stage
        font = build_font_tables()
        st.lst("CHARSET", list(font["CHARSET"]))
        st.lst("GNUM", font["GNUM"])
        st.lst("GI", font["GI"])
        st.lst("GC", font["GC"])
        st.lst("LT", [str(e[0]) for e in self.scene])
        st.lst("LX", [str(e[1]) for e in self.scene])
        st.lst("LY", [str(e[2]) for e in self.scene])
        st.lst("LW", [str(e[3]) for e in self.scene])
        st.lst("LH", [str(e[4]) for e in self.scene])
        st.lst("LC1", [e[5] for e in self.scene])
        st.lst("LC2", [e[6] for e in self.scene])
        st.lst("LS", [str(e[7]) for e in self.scene])
        st.lst("LTX", [e[8] for e in self.scene])
        n = len(self.scene)
        max_idx = max(list(self.es.keys()) + list(self.ee.keys()) + [0])
        es_items, ee_items = [], []
        for i in range(1, max_idx + 1):
            es_items.append(str(self.es.get(i, n + 1)))
            ee_items.append(str(self.ee.get(i, 0)))
        st.lst("ES", es_items)
        st.lst("EE", ee_items)
        st.lst("CRX1", [str(r[0]) for r in self.click_regions])
        st.lst("CRY1", [str(r[1]) for r in self.click_regions])
        st.lst("CRX2", [str(r[2]) for r in self.click_regions])
        st.lst("CRY2", [str(r[3]) for r in self.click_regions])
        st.lst("CRN", [r[4] for r in self.click_regions])
        st.lst("PX", [])
        st.lst("PY", [])
        st.lst("XS", [])
        if self.mode == "3d":
            st.lst("VX", [str(v[0]) for v in self.verts])
            st.lst("VY", [str(v[1]) for v in self.verts])
            st.lst("VZ", [str(v[2]) for v in self.verts])
            st.lst("E1", [str(e[0]) for e in self.edges])
            st.lst("E2", [str(e[1]) for e in self.edges])
            st.lst("EC3", [str(e[2]) for e in self.edges])
            st.lst("C3D", list(self.edge_colors))
        st.lst("KEYS", [])
        for name, value in self.global_vars().items():
            st.var(name, value)

    def global_vars(self) -> dict:
        sc = self.fit_scale()
        ox = (480 - self.page_w * sc) / 2
        oy = 180 + (360 - self.page_h * sc) / 2
        g = {
            "SC": round(sc, 4), "OX": round(ox, 2), "OY": round(oy, 2),
            "DIRTY": 0, "MX": 0, "MY": 0, "PMD": 0, "COL": "#000000",
            "TLW": 1, "TXF": 0, "TYF": 0, "TRF": 0,
            "LI": 0, "LJ": 0, "LK": 0, "TI": 0,
            "TA": 0, "TB": 0, "TC": 0, "TD": 0, "TE": 0, "TF": 0,
            "HAVE_RAF": 1 if self.frame_procs else 0,
            "MODE3D": 1 if self.mode == "3d" else 0,
            "YAW": 0.6, "PIT": 0.4, "DST": 400, "FOCAL": 300,
            "AUTO": 1 if getattr(self, "AUTO3D", False) else 0,
            "PSPACE": 0, "PMX": 0, "PMY": 0, "LASTKEY": "",
            "BG": getattr(self, "page_bg", "#ffffff"),
        }
        return g

    # -- runtime procedures ---------------------------------------------------

    def define_procs(self):
        if self._procs_defined:
            return
        self._procs_defined = True
        self._def_r()
        self._def_b()
        self._def_l()
        self._def_c()
        self._def_t()
        self._def_canvas_ops()
        self._def_dom_ops()
        self._def_redraw()
        if self.mode == "3d":
            self._def_render3d()

    def _line_to(self, scr: Script, x1, y1, x2, y2) -> str:
        cg = self.cg
        scr.run(
            cg.gotoxy(x1, y1),
            cg.pen_down(),
            cg.gotoxy(x2, y2),
            cg.pen_up(),
        )
        return scr.last

    def _path_seg(self, scr: Script, step) -> None:
        cg = self.cg
        self._line_to(scr,
                      cg.item_of("XS" if step == 2 else "PX", cg.v("LI")),
                      cg.item_of("PY", cg.v("LI")) if step != 2
                      else scr.cg.v("TC"),
                      cg.item_of("XS" if step == 2 else "PX",
                                 cg.add_(cg.v("LI"), N(1))),
                      cg.item_of("PY", cg.add_(cg.v("LI"), N(1)))
                      if step != 2 else scr.cg.v("TC"))
        scr.add(cg.change_var("LI", step))

    def _pen_color_size(self, scr: Script, color_val, size_val):
        cg = self.cg
        scr.run(
            cg.set_var_lit("COL", color_val),
            cg.pen_color(cg.v("COL")),
            cg.pen_size(size_val),
        )

    def _def_r(self):
        cg = self.cg
        def_id, _ = cg.define("r %s %s %s %s %s",
                              ["x", "y", "w", "h", "color"])
        s = Script(cg, def_id)
        x, y, w, h = (cg.arg(a) for a in ("x", "y", "w", "h"))
        self._pen_color_size(s, cg.arg("color"),
                             cg.mul_(h, cg.v("SC")))
        self._line_to(s,
                      cg.add_(cg.v("OX"), cg.mul_(cg.add_(x, cg.div_(w, N(2))), cg.v("SC"))),
                      cg.sub_(cg.v("OY"), cg.mul_(cg.add_(y, cg.div_(h, N(2))), cg.v("SC"))),
                      cg.add_(cg.v("OX"), cg.mul_(cg.add_(x, cg.div_(w, N(2))), cg.v("SC"))),
                      cg.sub_(cg.v("OY"), cg.mul_(cg.add_(y, cg.div_(h, N(2))), cg.v("SC"))))

    def _def_b(self):
        cg = self.cg
        def_id, _ = cg.define("b %s %s %s %s %s %s",
                              ["x", "y", "w", "h", "color", "size"])
        s = Script(cg, def_id)
        x, y, w, h = (cg.arg(a) for a in ("x", "y", "w", "h"))
        self._pen_color_size(s, cg.arg("color"),
                             cg.mul_(cg.arg("size"), cg.v("SC")))
        x1 = cg.add_(cg.v("OX"), cg.mul_(x, cg.v("SC")))
        y1 = cg.sub_(cg.v("OY"), cg.mul_(y, cg.v("SC")))
        x2 = cg.add_(cg.v("OX"), cg.mul_(cg.add_(x, w), cg.v("SC")))
        y2 = cg.sub_(cg.v("OY"), cg.mul_(cg.add_(y, h), cg.v("SC")))
        # top
        self._line_to(s, x1, y1, x2, y1)
        # right
        self._line_to(s, x2, y1, x2, y2)
        # bottom
        self._line_to(s, x2, y2, x1, y2)
        # left
        self._line_to(s, x1, y2, x1, y1)

    def _def_l(self):
        cg = self.cg
        def_id, _ = cg.define("l %s %s %s %s %s %s",
                              ["x1", "y1", "x2", "y2", "color", "size"])
        s = Script(cg, def_id)
        self._pen_color_size(s, cg.arg("color"),
                             cg.mul_(cg.arg("size"), cg.v("SC")))
        self._line_to(s,
                      cg.add_(cg.v("OX"), cg.mul_(cg.arg("x1"), cg.v("SC"))),
                      cg.sub_(cg.v("OY"), cg.mul_(cg.arg("y1"), cg.v("SC"))),
                      cg.add_(cg.v("OX"), cg.mul_(cg.arg("x2"), cg.v("SC"))),
                      cg.sub_(cg.v("OY"), cg.mul_(cg.arg("y2"), cg.v("SC"))))

    def _def_c(self):
        cg = self.cg
        def_id, _ = cg.define("c %s %s %s %s", ["x", "y", "r", "color"])
        s = Script(cg, def_id)
        self._pen_color_size(s, cg.arg("color"),
                             cg.mul_(cg.mul_(cg.arg("r"), N(2)), cg.v("SC")))
        self._line_to(s,
                      cg.add_(cg.v("OX"), cg.mul_(cg.arg("x"), cg.v("SC"))),
                      cg.sub_(cg.v("OY"), cg.mul_(cg.arg("y"), cg.v("SC"))),
                      cg.add_(cg.v("OX"), cg.mul_(cg.arg("x"), cg.v("SC"))),
                      cg.sub_(cg.v("OY"), cg.mul_(cg.arg("y"), cg.v("SC"))))

    def _def_t(self):
        cg = self.cg
        def_id, _ = cg.define("t %s %s %s %s %s",
                              ["s", "x", "y", "size", "color"])
        s = Script(cg, def_id)

        def glyph_loop(b4: Script):
            b4.run(
                cg.set_var_lit("TI", N(0)),
                cg.repeat_(cg.item_of("GC", cg.v("LJ")),
                           lambda b5: self._glyph_step(b5)),
            )

        # closure defined after _glyph_seg exists; use late binding via method


        def char_loop(b3: Script):
            b3.run(
                cg.set_var_lit("LK", cg.item_of("GI", cg.v("LJ"))),
                cg.if_(cg.gt_(cg.item_of("GC", cg.v("LJ")), N(0)), glyph_loop),
            )

        def find_code(b2: Script):
            b2.add(cg.change_var("LJ", N(1)))

        def text_loop(b: Script):
            b.run(
                cg.set_var_lit("TE", cg.letter_of(cg.v("LI"), cg.arg("s"))),
                cg.set_var_lit("LJ", N(1)),
                cg.repeat_until(
                    cg.or_(cg.gt_(cg.v("LJ"), N(95)),
                           cg.eq_(cg.letter_of(cg.v("LJ"), cg.v("CHARSET")),
                                  cg.v("TE"))),
                    find_code),
                cg.if_(cg.lt_(cg.v("LJ"), N(96)), char_loop),
                cg.change_var("TA", cg.v("TD")),
                cg.change_var("LI", N(1)),
            )

        s.run(
            cg.set_var_lit("COL", cg.arg("color")),
            cg.pen_color(cg.v("COL")),
            cg.set_var_lit("TA", cg.add_(cg.v("OX"),
                                         cg.mul_(cg.arg("x"), cg.v("SC")))),
            cg.set_var_lit("TB", cg.sub_(cg.v("OY"),
                                         cg.mul_(cg.arg("y"), cg.v("SC")))),
            cg.set_var_lit("TC", cg.div_(cg.mul_(cg.arg("size"), cg.v("SC")),
                                         N(7))),
            cg.set_var_lit("TD", cg.mul_(cg.arg("size"),
                                         cg.mul_(cg.v("SC"), N(CHAR_ADVANCE)))),
            cg.set_var_lit("LI", N(1)),
            cg.repeat_(cg.str_len(cg.arg("s")), text_loop),
        )

    def _glyph_step(self, b5: Script):
        self._glyph_seg(b5)
        b5.add(self.cg.change_var("TI", N(4)))

    def _glyph_seg(self, b5: Script):
        """Draw one glyph segment: GNUM[LK+TI .. LK+TI+3]."""
        cg = self.cg
        base = cg.add_(cg.v("LK"), cg.v("TI"))
        x1 = cg.item_of("GNUM", base)
        y1 = cg.item_of("GNUM", cg.add_(base, N(1)))
        x2 = cg.item_of("GNUM", cg.add_(base, N(2)))
        y2 = cg.item_of("GNUM", cg.add_(base, N(3)))
        self._line_to(b5,
                      cg.add_(cg.v("TA"), cg.mul_(x1, cg.v("TC"))),
                      cg.sub_(cg.v("TB"), cg.mul_(y1, cg.v("TC"))),
                      cg.add_(cg.v("TA"), cg.mul_(x2, cg.v("TC"))),
                      cg.sub_(cg.v("TB"), cg.mul_(y2, cg.v("TC"))))
        return b5.last

    # -- canvas ops ---------------------------------------------------------

    def _def_canvas_ops(self):
        cg = self.cg

        def_id, _ = cg.define("cb %s %s %s %s", ["x1", "y1", "x2", "y2"])
        s = Script(cg, def_id)
        self._canvas_line_body(s, cg.arg("x1"), cg.arg("y1"),
                               cg.arg("x2"), cg.arg("y2"))

        def_id, _ = cg.define("cl %s %s %s %s", ["x1", "y1", "x2", "y2"])
        s = Script(cg, def_id)
        s.add(cg.pen_color(cg.v("COL")))
        s.add(cg.pen_size(cg.mul_(cg.v("TLW"), cg.v("SC"))))
        self._canvas_line_body(s, cg.arg("x1"), cg.arg("y1"),
                               cg.arg("x2"), cg.arg("y2"))

        def_id, _ = cg.define("cr %s %s %s %s", ["x", "y", "w", "h"])
        s = Script(cg, def_id)
        s.add(cg.pen_color(cg.v("COL")))
        s.add(cg.if_else(
            cg.eq_(cg.v("TRF"), N(0)),
            lambda b: b.run(
                cg.pen_size(cg.mul_(cg.arg("h"), cg.v("SC"))),
                cg.gotoxy(
                    cg.add_(cg.v("OX"), cg.mul_(
                        cg.add_(cg.add_(cg.v("TXF"), cg.arg("x")),
                                cg.div_(cg.arg("w"), N(2))), cg.v("SC"))),
                    cg.sub_(cg.v("OY"), cg.mul_(
                        cg.add_(cg.add_(cg.v("TYF"), cg.arg("y")),
                                cg.div_(cg.arg("h"), N(2))), cg.v("SC")))),
                cg.pen_down(), cg.pen_up()),
            lambda b: b.run(
                cg.call("cb %s %s %s %s",
                        [cg.arg("x"), cg.arg("y"),
                         cg.add_(cg.arg("x"), cg.arg("w")), cg.arg("y")]),
                cg.call("cb %s %s %s %s",
                        [cg.add_(cg.arg("x"), cg.arg("w")), cg.arg("y"),
                         cg.add_(cg.arg("x"), cg.arg("w")),
                         cg.add_(cg.arg("y"), cg.arg("h"))]),
                cg.call("cb %s %s %s %s",
                        [cg.add_(cg.arg("x"), cg.arg("w")),
                         cg.add_(cg.arg("y"), cg.arg("h")),
                         cg.arg("x"), cg.add_(cg.arg("y"), cg.arg("h"))]),
                cg.call("cb %s %s %s %s",
                        [cg.arg("x"), cg.add_(cg.arg("y"), cg.arg("h")),
                         cg.arg("x"), cg.arg("y")]),
            )))

        def_id, _ = cg.define("cf %s %s %s", ["x", "y", "r"])
        s = Script(cg, def_id)
        s.run(
            cg.pen_color(cg.v("COL")),
            cg.pen_size(cg.mul_(cg.mul_(cg.arg("r"), N(2)), cg.v("SC"))),
            cg.gotoxy(
                cg.add_(cg.v("OX"), cg.mul_(
                    cg.add_(cg.v("TXF"), cg.arg("x")), cg.v("SC"))),
                cg.sub_(cg.v("OY"), cg.mul_(
                    cg.add_(cg.v("TYF"), cg.arg("y")), cg.v("SC")))),
            cg.pen_down(), cg.pen_up())

        def_id, _ = cg.define("cp %s %s", ["x", "y"])
        s = Script(cg, def_id)
        tx, ty = self._emit_transform(s, cg.arg("x"), cg.arg("y"))
        s.run(
            cg.add_to("PX", cg.add_(cg.v("OX"), cg.mul_(tx, cg.v("SC")))),
            cg.add_to("PY", cg.sub_(cg.v("OY"), cg.mul_(ty, cg.v("SC")))),
        )

        def_id, _ = cg.define("pc", [])
        s = Script(cg, def_id)
        s.run(cg.clear_list("PX"), cg.clear_list("PY"))

        def_id, _ = cg.define("cpx", [])
        s = Script(cg, def_id)
        s.add(cg.if_(cg.gt_(cg.list_len("PX"), N(0)),
                     lambda b: b.run(
                         cg.add_to("PX", cg.item_of("PX", N(1))),
                         cg.add_to("PY", cg.item_of("PY", N(1))))))

        def_id, _ = cg.define("ca %s %s %s %s %s",
                              ["x", "y", "r", "a0", "a1"])
        s = Script(cg, def_id)
        s.run(
            cg.set_var_lit("LI", N(0)),
            cg.repeat_(N(12),
                       lambda b: b.run(
                           cg.set_var_lit("TE",
                                          cg.add_(cg.arg("a0"),
                                                  cg.div_(cg.mul_(
                                                      cg.sub_(cg.arg("a1"),
                                                              cg.arg("a0")),
                                                      cg.v("LI")), N(12)))),
                           cg.set_var_lit("TA",
                                          cg.add_(cg.arg("x"),
                                                  cg.mul_(cg.arg("r"),
                                                          cg.mathop("cos",
                                                                    cg.v("TE"))))),
                           cg.set_var_lit("TB",
                                          cg.add_(cg.arg("y"),
                                                  cg.mul_(cg.arg("r"),
                                                          cg.mathop("sin",
                                                                    cg.v("TE"))))),
                           cg.call("cp %s %s", [cg.v("TA"), cg.v("TB")]),
                           cg.change_var("LI", N(1)))),
        )

        def_id, _ = cg.define("ps", [])
        s = Script(cg, def_id)
        s.add(cg.pen_color(cg.v("COL")))
        s.add(cg.pen_size(cg.mul_(cg.v("TLW"), cg.v("SC"))))
        s.add(cg.if_(cg.gt_(cg.list_len("PX"), N(1)),
                     lambda b: b.run(
                         cg.set_var_lit("LI", N(1)),
                         cg.repeat_(cg.sub_(cg.list_len("PX"), N(1)),
                                    lambda b2: self._path_seg(b2, N(1))))))

        def_id, _ = cg.define("pf", [])
        s = Script(cg, def_id)
        self._path_fill_body(s)

    def _canvas_line_body(self, s: Script, x1, y1, x2, y2):
        cg = self.cg
        s.run(
            cg.set_var_lit("TA", cg.sub_(x1, cg.v("TXF"))),
            cg.set_var_lit("TB", cg.sub_(y1, cg.v("TYF"))),
            cg.set_var_lit("TC", cg.sub_(x2, cg.v("TXF"))),
            cg.set_var_lit("TD", cg.sub_(y2, cg.v("TYF"))),
            cg.set_var_lit("TE", cg.mathop("cos", cg.v("TRF"))),
            cg.set_var_lit("TF", cg.mathop("sin", cg.v("TRF"))),
        )
        rx1 = cg.sub_(cg.mul_(cg.v("TA"), cg.v("TE")),
                      cg.mul_(cg.v("TB"), cg.v("TF")))
        ry1 = cg.add_(cg.mul_(cg.v("TA"), cg.v("TF")),
                      cg.mul_(cg.v("TB"), cg.v("TE")))
        rx2 = cg.sub_(cg.mul_(cg.v("TC"), cg.v("TE")),
                      cg.mul_(cg.v("TD"), cg.v("TF")))
        ry2 = cg.add_(cg.mul_(cg.v("TC"), cg.v("TF")),
                      cg.mul_(cg.v("TD"), cg.v("TE")))
        sx1 = cg.add_(cg.v("OX"), cg.mul_(cg.add_(cg.v("TXF"), rx1), cg.v("SC")))
        sy1 = cg.sub_(cg.v("OY"), cg.mul_(cg.add_(cg.v("TYF"), ry1), cg.v("SC")))
        sx2 = cg.add_(cg.v("OX"), cg.mul_(cg.add_(cg.v("TXF"), rx2), cg.v("SC")))
        sy2 = cg.sub_(cg.v("OY"), cg.mul_(cg.add_(cg.v("TYF"), ry2), cg.v("SC")))
        self._line_to(s, sx1, sy1, sx2, sy2)

    def _emit_transform(self, s: Script, x, y) -> tuple[str, str]:
        """Emit statements storing transformed page coords in TA/TB.
        Returns (var_expr_x, var_expr_y) referencing the temps."""
        cg = self.cg
        s.run(
            cg.set_var_lit("TA", cg.sub_(x, cg.v("TXF"))),
            cg.set_var_lit("TB", cg.sub_(y, cg.v("TYF"))),
        )
        rx = cg.sub_(cg.mul_(cg.v("TA"), cg.mathop("cos", cg.v("TRF"))),
                     cg.mul_(cg.v("TB"), cg.mathop("sin", cg.v("TRF"))))
        ry = cg.add_(cg.mul_(cg.v("TA"), cg.mathop("sin", cg.v("TRF"))),
                     cg.mul_(cg.v("TB"), cg.mathop("cos", cg.v("TRF"))))
        # store back into TA/TB
        s.run(
            cg.set_var_lit("TA", cg.add_(cg.v("TXF"), rx)),
            cg.set_var_lit("TB", cg.add_(cg.v("TYF"), ry)),
        )
        return cg.v("TA"), cg.v("TB")

    def _path_fill_body(self, s: Script):
        cg = self.cg
        s.add(cg.pen_color(cg.v("COL")))
        s.add(cg.if_(cg.gt_(cg.list_len("PX"), N(2)),
                     lambda b: b.run(
                         cg.set_var_lit("LI", N(1)),
                         cg.set_var_lit("TA", cg.item_of("PY", N(1))),
                         cg.set_var_lit("TB", cg.item_of("PY", N(1))),
                         cg.repeat_(cg.list_len("PY"),
                                    lambda b2: b2.run(
                                        cg.if_(cg.lt_(cg.item_of("PY", cg.v("LI")),
                                                      cg.v("TA")),
                                               lambda b3: b3.add(
                                                   cg.set_var_lit("TA",
                                                                  cg.item_of("PY", cg.v("LI"))))),
                                        cg.if_(cg.gt_(cg.item_of("PY", cg.v("LI")),
                                                      cg.v("TB")),
                                               lambda b3: b3.add(
                                                   cg.set_var_lit("TB",
                                                                  cg.item_of("PY", cg.v("LI"))))),
                                        cg.change_var("LI", N(1)))),
                         cg.set_var_lit("TC", cg.mathop("floor", cg.v("TA"))),
                         cg.repeat_until(cg.gt_(cg.v("TC"), cg.v("TB")),
                                         lambda b2: b2.run(
                                             self._scanline(b2),
                                             cg.change_var("TC", N(1)))),
                     )))

    def _scanline(self, b2: Script):
        cg = self.cg
        y = cg.v("TC")

        def seg_check(x1, y1, x2, y2):
            cond = cg.or_(
                cg.and_(cg.lt_(y1, y), cg.gt_(y2, y)),
                cg.and_(cg.lt_(y2, y), cg.gt_(y1, y)))
            xi = cg.add_(x1, cg.div_(
                cg.mul_(cg.sub_(y, y1), cg.sub_(x2, x1)),
                cg.sub_(y2, y1)))
            return cond, xi

        def collect(b3: Script, x1, y1, x2, y2):
            cond, xi = seg_check(x1, y1, x2, y2)
            b3.add(cg.if_(cond, lambda b4: b4.add(cg.add_to("XS", xi))))

        b2.run(
            cg.clear_list("XS"),
            cg.set_var_lit("LJ", N(1)),
            cg.repeat_(cg.sub_(cg.list_len("PX"), N(1)),
                       lambda b3: b3.run(
                           collect(b3, cg.item_of("PX", cg.v("LJ")),
                                   cg.item_of("PY", cg.v("LJ")),
                                   cg.item_of("PX", cg.add_(cg.v("LJ"), N(1))),
                                   cg.item_of("PY", cg.add_(cg.v("LJ"), N(1)))),
                           cg.change_var("LJ", N(1)))),
            collect(b2, cg.item_of("PX", cg.list_len("PX")),
                    cg.item_of("PY", cg.list_len("PX")),
                    cg.item_of("PX", N(1)), cg.item_of("PY", N(1))),
            self._insertion_sort(b2),
            cg.if_(cg.gt_(cg.list_len("XS"), N(1)),
                   lambda b3: b3.run(
                       cg.pen_size(N(1)),
                       cg.set_var_lit("LI", N(1)),
                       cg.repeat_(cg.mathop("floor",
                                            cg.div_(cg.list_len("XS"), N(2))),
                                  lambda b4: self._path_seg(b4, N(2))),
                   )))

    def _insertion_sort(self, s: Script):
        cg = self.cg
        s.add(cg.if_(cg.gt_(cg.list_len("XS"), N(1)),
                     lambda b: b.run(
                         cg.set_var_lit("LI", N(2)),
                         cg.repeat_(cg.sub_(cg.list_len("XS"), N(1)),
                                    lambda b2: b2.run(
                                        cg.set_var_lit("TE",
                                                       cg.item_of("XS", cg.v("LI"))),
                                        cg.set_var_lit("LJ",
                                                       cg.sub_(cg.v("LI"), N(1))),
                                        cg.repeat_until(
                                            cg.or_(cg.lt_(cg.v("LJ"), N(1)),
                                                   cg.lt_(cg.item_of("XS", cg.v("LJ")),
                                                          cg.v("TE"))),
                                            lambda b3: b3.run(
                                                cg.replace_of("XS",
                                                              cg.add_(cg.v("LJ"), N(1)),
                                                              cg.item_of("XS", cg.v("LJ"))),
                                                cg.change_var("LJ", N(-1)))),
                                        cg.replace_of("XS",
                                                      cg.add_(cg.v("LJ"), N(1)),
                                                      cg.v("TE")),
                                        cg.change_var("LI", N(1)))))))

    # -- DOM mutators ---------------------------------------------------------

    def _def_dom_ops(self):
        cg = self.cg

        def_id, _ = cg.define("md", [])
        s = Script(cg, def_id)
        s.add(cg.set_var_lit("DIRTY", N(1)))

        def_id, _ = cg.define("dt %s %s", ["idx", "val"])
        s = Script(cg, def_id)
        idx = cg.arg("idx")
        s.run(
            cg.set_var_lit("LI", cg.item_of("ES", idx)),
            cg.repeat_(cg.add_(cg.sub_(cg.item_of("EE", idx),
                                       cg.item_of("ES", idx)), N(1)),
                       lambda b: b.run(
                           cg.if_(cg.eq_(cg.item_of("LT", cg.v("LI")), N(5)),
                                  lambda b2: b2.add(
                                      cg.replace_of("LTX", cg.v("LI"),
                                                    cg.arg("val")))),
                           cg.change_var("LI", N(1)))),
            cg.call("md", []),
        )

        for proccode, types, field in (("db %s %s", (1, 2, 4), "LC1"),
                                       ("dc %s %s", (3, 5), "LC1")):
            def_id, _ = cg.define(proccode, ["idx", "color"])
            s = Script(cg, def_id)
            idx = cg.arg("idx")
            if proccode.startswith("db"):
                s.run(
                    cg.set_var_lit("LI", cg.item_of("ES", idx)),
                    cg.repeat_(cg.add_(cg.sub_(cg.item_of("EE", idx),
                                               cg.item_of("ES", idx)), N(1)),
                               lambda b: b.run(
                                   cg.if_(
                                       cg.or_(cg.eq_(cg.item_of("LT", cg.v("LI")), N(1)),
                                              cg.eq_(cg.item_of("LT", cg.v("LI")), N(4))),
                                       lambda b2: b2.add(
                                           cg.replace_of("LC1", cg.v("LI"),
                                                         cg.arg("color")))),
                                   cg.if_(cg.eq_(cg.item_of("LT", cg.v("LI")), N(2)),
                                          lambda b2: b2.add(
                                              cg.replace_of("LC2", cg.v("LI"),
                                                            cg.arg("color")))),
                                   cg.change_var("LI", N(1)))),
                    cg.call("md", []),
                )
            else:
                s.run(
                    cg.set_var_lit("LI", cg.item_of("ES", idx)),
                    cg.repeat_(cg.add_(cg.sub_(cg.item_of("EE", idx),
                                               cg.item_of("ES", idx)), N(1)),
                               lambda b: b.run(
                                   cg.if_(cg.eq_(cg.item_of("LT", cg.v("LI")), N(5)),
                                          lambda b2: b2.add(
                                              cg.replace_of("LC1", cg.v("LI"),
                                                            cg.arg("color")))),
                                   cg.change_var("LI", N(1)))),
                    cg.call("md", []),
                )

        def_id, _ = cg.define("dh %s", ["idx"])
        s = Script(cg, def_id)
        idx = cg.arg("idx")
        s.run(
            cg.set_var_lit("LI", cg.item_of("ES", idx)),
            cg.repeat_(cg.add_(cg.sub_(cg.item_of("EE", idx),
                                       cg.item_of("ES", idx)), N(1)),
                       lambda b: b.run(
                           cg.replace_of("LT", cg.v("LI"), N(0)),
                           cg.change_var("LI", N(1)))),
            cg.call("md", []),
        )

    # -- redraw ---------------------------------------------------------------

    def _def_redraw(self):
        cg = self.cg
        def_id, _ = cg.define("rd", [])
        s = Script(cg, def_id)
        s.add(cg.pen_clear())
        s.run(
            cg.set_var_lit("LI", N(1)),
            cg.repeat_(cg.list_len("LT"),
                       lambda b: b.run(
                           cg.if_(cg.eq_(cg.item_of("LT", cg.v("LI")), N(1)),
                                  lambda b2: b2.add(cg.call(
                                      "r %s %s %s %s %s",
                                      [cg.item_of("LX", cg.v("LI")),
                                       cg.item_of("LY", cg.v("LI")),
                                       cg.item_of("LW", cg.v("LI")),
                                       cg.item_of("LH", cg.v("LI")),
                                       cg.item_of("LC1", cg.v("LI"))]))),
                           cg.if_(cg.eq_(cg.item_of("LT", cg.v("LI")), N(2)),
                                  lambda b2: b2.add(cg.call(
                                      "b %s %s %s %s %s %s",
                                      [cg.item_of("LX", cg.v("LI")),
                                       cg.item_of("LY", cg.v("LI")),
                                       cg.item_of("LW", cg.v("LI")),
                                       cg.item_of("LH", cg.v("LI")),
                                       cg.item_of("LC2", cg.v("LI")),
                                       cg.item_of("LS", cg.v("LI"))]))),
                           cg.if_(cg.eq_(cg.item_of("LT", cg.v("LI")), N(3)),
                                  lambda b2: b2.add(cg.call(
                                      "l %s %s %s %s %s %s",
                                      [cg.item_of("LX", cg.v("LI")),
                                       cg.item_of("LY", cg.v("LI")),
                                       cg.item_of("LW", cg.v("LI")),
                                       cg.item_of("LH", cg.v("LI")),
                                       cg.item_of("LC2", cg.v("LI")),
                                       cg.item_of("LS", cg.v("LI"))]))),
                           cg.if_(cg.eq_(cg.item_of("LT", cg.v("LI")), N(4)),
                                  lambda b2: b2.add(cg.call(
                                      "c %s %s %s %s",
                                      [cg.item_of("LX", cg.v("LI")),
                                       cg.item_of("LY", cg.v("LI")),
                                       cg.item_of("LW", cg.v("LI")),
                                       cg.item_of("LC1", cg.v("LI"))]))),
                           cg.if_(cg.eq_(cg.item_of("LT", cg.v("LI")), N(5)),
                                  lambda b2: b2.add(cg.call(
                                      "t %s %s %s %s %s",
                                      [cg.item_of("LTX", cg.v("LI")),
                                       cg.item_of("LX", cg.v("LI")),
                                       cg.item_of("LY", cg.v("LI")),
                                       cg.item_of("LS", cg.v("LI")),
                                       cg.item_of("LC1", cg.v("LI"))]))),
                           cg.change_var("LI", N(1)),
                       )))

    # -- 3D -------------------------------------------------------------------

    def add_vertex(self, x: float, y: float, z: float) -> int:
        self.verts.append((round(float(x), 3), round(float(y), 3),
                           round(float(z), 3)))
        return len(self.verts)

    def add_edge_color(self, color: str) -> int:
        if color not in self.edge_colors:
            self.edge_colors.append(color)
        return self.edge_colors.index(color)

    def add_edge(self, i1: int, i2: int, color_idx: int):
        self.edges.append((i1, i2, color_idx))

    def _def_render3d(self):
        cg = self.cg
        def_id, _ = cg.define("r3", [])
        s = Script(cg, def_id)
        cosY = cg.mathop("cos", cg.v("YAW"))
        sinY = cg.mathop("sin", cg.v("YAW"))
        cosP = cg.mathop("cos", cg.v("PIT"))
        sinP = cg.mathop("sin", cg.v("PIT"))

        def rotate_vertex(i):
            """vertex i -> rotated x in TA, rotated y in TB, depth in TC."""
            return [
                cg.set_var_lit("TA", cg.item_of("VX", i)),
                cg.set_var_lit("TB", cg.item_of("VY", i)),
                cg.set_var_lit("TC", cg.item_of("VZ", i)),
                cg.set_var_lit("TE",
                               cg.add_(cg.mul_(cg.v("TA"), cosY),
                                       cg.mul_(cg.v("TC"), sinY))),
                cg.set_var_lit("TF",
                               cg.sub_(cg.mul_(cg.v("TC"), cosY),
                                       cg.mul_(cg.v("TA"), sinY))),
                cg.set_var_lit("TA", cg.v("TE")),
                cg.set_var_lit("TE",
                               cg.sub_(cg.mul_(cg.v("TB"), cosP),
                                       cg.mul_(cg.v("TF"), sinP))),
                cg.set_var_lit("TF",
                               cg.add_(cg.mul_(cg.v("TB"), sinP),
                                       cg.mul_(cg.v("TF"), cosP))),
                cg.set_var_lit("TB", cg.v("TE")),
                cg.set_var_lit("TC", cg.add_(cg.v("TF"), cg.v("DST"))),
                cg.if_(cg.lt_(cg.v("TC"), N(1)),
                       lambda b2: b2.add(cg.set_var_lit("TC", N(1)))),
            ]

        def project(out_x: str, out_y: str):
            return [
                cg.set_var_lit(out_x,
                               cg.div_(cg.mul_(cg.v("TA"), cg.v("FOCAL")),
                                       cg.v("TC"))),
                cg.set_var_lit(out_y,
                               cg.div_(cg.mul_(cg.sub_(N(0), cg.v("TB")),
                                               cg.v("FOCAL")), cg.v("TC"))),
            ]

        s.run(
            cg.set_var_lit("LI", N(1)),
            cg.repeat_(cg.list_len("E1"),
                       lambda b: (
                           b.run(
                               cg.pen_color(cg.item_of(
                                   "C3D", cg.item_of("EC3", cg.v("LI")))),
                               cg.pen_size(N(2)),
                               *rotate_vertex(cg.item_of("E1", cg.v("LI"))),
                               *project("LK", "TI"),
                               *rotate_vertex(cg.item_of("E2", cg.v("LI"))),
                               *project("LJ", "TD")),
                           self._line_to(b, cg.v("LK"), cg.v("TI"),
                                         cg.v("LJ"), cg.v("TD")),
                           b.add(cg.change_var("LI", N(1))),
                       )))

    # -- main scripts -----------------------------------------------------------

    def main_scripts(self, init_chain: Script | None = None):
        cg = self.cg

        flag = cg.hat_flag()
        if init_chain is not None:
            flag.adopt(init_chain)
        flag.run(
            cg.call("rd", []),
            cg.set_var_lit("PMD", N(0)),
            cg.set_var_lit("PMX", cg.block("sensing_mousex")),
            cg.set_var_lit("PMY", cg.block("sensing_mousey")),
        )

        forever_body = [
            cg.set_var_lit("MX",
                           cg.div_(cg.sub_(cg.block("sensing_mousex"), cg.v("OX")),
                                   cg.v("SC"))),
            cg.set_var_lit("MY",
                           cg.div_(cg.sub_(cg.v("OY"), cg.block("sensing_mousey")),
                                   cg.v("SC"))),
            cg.if_(cg.and_(cg.block("sensing_mousedown"),
                           cg.eq_(cg.v("PMD"), N(0))),
                   lambda b: b.add(self._click_chain(0))),
            cg.set_var_lit("PMD", cg.block("sensing_mousedown")),
        ]

        if self.mode == "3d":
            forever_body += self._controls3d()

        redraw_needed = cg.or_(cg.eq_(cg.v("HAVE_RAF"), N(1)),
                               cg.or_(cg.eq_(cg.v("MODE3D"), N(1)),
                                      cg.eq_(cg.v("DIRTY"), N(1))))
        frame_calls = [cg.call(p, []) for p in self.frame_procs]
        tail = [cg.set_var_lit("TXF", N(0)),
                cg.set_var_lit("TYF", N(0)),
                cg.set_var_lit("TRF", N(0))]
        if frame_calls:
            tail.append(cg.if_(cg.eq_(cg.v("HAVE_RAF"), N(1)),
                               lambda b: b.run(*frame_calls)))
        tail.append(cg.set_var_lit("DIRTY", N(0)))
        forever_body.append(cg.if_(redraw_needed,
                                   lambda b: b.run(cg.call("rd", []))))
        if self.mode == "3d":
            forever_body.append(cg.if_(cg.eq_(cg.v("MODE3D"), N(1)),
                                       lambda b: b.add(cg.call("r3", []))))
        forever_body += tail

        flag.add(cg.forever(lambda b: b.run(*forever_body)))

        for bname, proccode in self.click_procs.items():
            hat = cg.hat_broadcast(bname)
            hat.add(cg.call(proccode, []))

        for key, proccode in self.key_procs.items():
            hat = cg.hat_key(key)
            hat.add(cg.set_var_lit("LASTKEY", S(_SCRATCH_TO_JS.get(key, key))))
            hat.add(cg.call(proccode, []))

        if self.mode == "3d":
            self._key_hats3d()

    def _click_chain(self, k: int):
        """Nested if/else dispatch over click regions by index."""
        cg = self.cg
        n = len(self.click_regions)
        if n == 0 or k >= n:
            return None
        hit = cg.and_(
            cg.and_(cg.gt_(cg.v("MX"), cg.item_of("CRX1", cg.v("LI"))),
                    cg.lt_(cg.v("MX"), cg.item_of("CRX2", cg.v("LI")))),
            cg.and_(cg.gt_(cg.v("MY"), cg.item_of("CRY1", cg.v("LI"))),
                    cg.lt_(cg.v("MY"), cg.item_of("CRY2", cg.v("LI")))))
        name = self.click_regions[k][4]

        def dispatch(b: Script):
            if k + 1 < n:
                b.add(cg.if_else(cg.eq_(cg.v("LI"), N(k + 1)),
                                 lambda b2: b2.add(cg.broadcast(name)),
                                 lambda b2: b2.add(self._click_chain(k + 1))))
            else:
                b.add(cg.if_(cg.eq_(cg.v("LI"), N(k + 1)),
                             lambda b2: b2.add(cg.broadcast(name))))

        return cg.if_(hit, dispatch)

    def _controls3d(self) -> list[str]:
        cg = self.cg
        space_down = cg.block("sensing_keypressed",
                              fields={"KEY_OPTION": ["space"]})
        return [
            cg.if_(cg.block("sensing_mousedown"),
                   lambda b: b.run(
                       cg.change_var("YAW",
                                     cg.mul_(cg.sub_(cg.block("sensing_mousex"),
                                                     cg.v("PMX")), N(0.5))),
                       cg.change_var("PIT",
                                     cg.mul_(cg.sub_(cg.block("sensing_mousey"),
                                                     cg.v("PMY")), N(0.5))))),
            cg.set_var_lit("PMX", cg.block("sensing_mousex")),
            cg.set_var_lit("PMY", cg.block("sensing_mousey")),
            cg.if_(cg.and_(cg.eq_(cg.v("AUTO"), N(1)),
                           cg.eq_(cg.v("PSPACE"), N(0))),
                   lambda b: b.add(cg.change_var("YAW", N(1.5)))),
            cg.if_(cg.and_(space_down, cg.eq_(cg.v("PSPACE"), N(0))),
                   lambda b: b.run(
                       cg.if_(cg.eq_(cg.v("AUTO"), N(1)),
                              lambda b2: b2.add(cg.set_var_lit("AUTO", N(0)))),
                       cg.if_(cg.eq_(cg.v("AUTO"), N(0)),
                              lambda b2: b2.add(cg.set_var_lit("AUTO", N(1)))),
                       cg.set_var_lit("PSPACE", N(1)))),
            cg.if_(cg.not_(space_down),
                   lambda b: b.add(cg.set_var_lit("PSPACE", N(0)))),
        ]

    def _key_hats3d(self):
        cg = self.cg
        controls = {
            "left arrow": ("YAW", -4),
            "right arrow": ("YAW", 4),
            "up arrow": ("PIT", 3),
            "down arrow": ("PIT", -3),
            "z": ("DST", 15),
            "x": ("DST", -15),
        }
        for key, (var, delta) in controls.items():
            hat = cg.hat_key(key)
            hat.add(cg.change_var(var, N(delta)))
