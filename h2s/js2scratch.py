"""Compile a JS subset into Scratch custom blocks wired to the pen runtime.

Supported: variables, arithmetic, strings, comparisons, logic, if/else,
for/while loops, function declarations + calls, Math.*, DOM text/style
updates via getElementById, canvas 2D context drawing (pen), click and
keydown event handlers, requestAnimationFrame game loops, alert().
Anything outside the subset is skipped with a warning, never fatal.
"""
from __future__ import annotations

import math

from .css import parse_color
from .jsparse import JSSyntaxError, parse_js
from .render import Runtime, N, S
from .scratch import CodeGen, Script

KEYMAP_JS_TO_SCRATCH = {
    "ArrowLeft": "left arrow", "ArrowRight": "right arrow",
    "ArrowUp": "up arrow", "ArrowDown": "down arrow",
    " ": "space", "Spacebar": "space", "Enter": "enter",
    "Escape": "esc", "Tab": "tab", "Shift": "shift", "Control": "control",
    "Backspace": "backspace", "Delete": "delete",
}
COMMON_KEY_JS = ["ArrowLeft", "ArrowRight", "ArrowUp", "ArrowDown",
                 " ", "Enter"]

STYLE_SETTERS = {
    "background": "db", "backgroundColor": "db",
    "color": "dc",
}

RAD2DEG = 180.0 / math.pi


def fmt_num(v: float) -> str:
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    return repr(round(v, 6))


class Val:
    __slots__ = ("v", "stringy")

    def __init__(self, v, stringy=False):
        self.v = v
        self.stringy = stringy


class JSCompiler:
    def __init__(self, rt: Runtime, elem_index: dict, id_map: dict,
                 class_map: dict, tag_map: dict, root=None):
        self.rt = rt
        self.root = root
        self.cg: CodeGen = rt.cg
        self.elem_index = elem_index      # id(Node) -> 1-based index
        self.id_map = id_map              # id string -> Node
        self.class_map = class_map        # class -> [Node]
        self.tag_map = tag_map            # tag -> [Node]
        self.funcs: dict[str, dict] = {}
        self.proc_of_func: dict[str, str] = {}
        self.el_vars: dict[str, int] = {}
        self.ctx_vars: dict[str, int] = {}
        self.warnings: list[str] = []
        self._canvas_font: dict[int, float] = {}
        self._counter = 0
        self.init_script: Script | None = None

    # -- helpers ------------------------------------------------------------

    def warn(self, msg: str):
        if msg not in self.warnings:
            self.warnings.append(msg)

    def new_scope(self, params: list[str], body: list[dict]):
        """Params assigned anywhere in the body get a backing variable."""
        assigned = set()
        self._scan_assigns(body, assigned)
        return {p: ("var" if p in assigned else "arg") for p in params}

    def _scan_assigns(self, stmts, out: set):
        for st in stmts:
            t = st.get("t")
            if t == "assign":
                if st["target"].get("t") == "name":
                    out.add(st["target"]["v"])
                self._scan_assign_expr(st["value"], out)
            elif t in ("if",):
                self._scan_assigns(st["then"], out)
                if st.get("else"):
                    self._scan_assigns(st["else"], out)
            elif t in ("for",):
                if st.get("init"):
                    self._scan_assigns([st["init"]], out)
                self._scan_assigns(st["body"], out)
            elif t == "while":
                self._scan_assigns(st["body"], out)
            elif t == "block":
                self._scan_assigns(st["body"], out)
            elif t == "var":
                if st.get("init"):
                    self._scan_assign_expr(st["init"], out)

    def _scan_assign_expr(self, e, out: set):
        if not isinstance(e, dict):
            return
        t = e.get("t")
        if t == "assign" and e["target"].get("t") == "name":
            out.add(e["target"]["v"])
        for key in ("l", "r", "e", "c", "a", "b", "value", "init", "idx",
                    "obj", "callee"):
            if key in e and isinstance(e[key], dict):
                self._scan_assign_expr(e[key], out)
        for key in ("args", "items", "then", "else", "body"):
            if key in e and isinstance(e[key], list):
                for item in e[key]:
                    if isinstance(item, dict):
                        self._scan_assigns([item], out) \
                            if key in ("then", "else", "body") \
                            else self._scan_assign_expr(item, out)

    # -- program ------------------------------------------------------------

    def compile_program(self, ast: list[dict]):
        for st in ast:
            if st.get("t") == "func" and st.get("name"):
                self.funcs[st["name"]] = st
        for st in ast:
            self.compile_top(st)
        if self.root is not None:
            self.compile_dom_attributes(self.root)

    def compile_dom_attributes(self, root):
        """Wire onclick="..." attributes to click regions."""
        for node in root.walk():
            if node.tag == "#text":
                continue
            attr = node.attrs.get("onclick") or node.attrs.get("onmousedown")
            if not attr:
                continue
            el = self.elem_index.get(id(node))
            if el is None:
                continue
            try:
                body = parse_js(attr)
            except JSSyntaxError as exc:
                self.warn("onclick attribute parse error: %s" % exc)
                continue
            self._counter += 1
            fname = "onclick%d" % self._counter
            fdef = {"t": "func", "name": fname, "params": [], "body": body}
            self.funcs[fname] = fdef
            self.compile_func_def(fdef)
            code = self.proc_of_func.get(fname)
            if code:
                self.register_click(el, code)

    def compile_top(self, st: dict):
        t = st.get("t")
        if t == "func":
            self.compile_func_def(st)
            return
        if self.init_script is None:
            self.init_script = Script(self.cg)
        if t == "var":
            if st.get("init"):
                self.bind_var(st["name"], st["init"])
                val = self.compile_expr(st["init"])
                self.init_script.add(
                    self.cg.set_var_lit("js_" + st["name"], val.v))
        elif t == "expr":
            self.compile_expr_stmt_into(self.init_script, st["e"])
        elif t in ("if", "for", "while", "block"):
            self.compile_stmt(self.init_script, st)
        else:
            self.warn("unsupported top-level statement: %s" % t)

    # -- functions ------------------------------------------------------------

    def proccode_for(self, name: str, arity: int) -> str:
        code = "fn %s" % name
        if arity:
            code += " " + " ".join(["%s"] * arity)
        return code

    def compile_func_def(self, st: dict):
        name = st["name"]
        if name in self.proc_of_func:
            return
        scope = self.new_scope(st["params"], st["body"])
        code = self.proccode_for(name, len(st["params"]))
        def_id, proc = self.cg.define(code, list(st["params"]))
        self.proc_of_func[name] = code
        s = Script(self.cg, def_id)
        for p, kind in scope.items():
            if kind == "var":
                idx = st["params"].index(p)
                s.add(self.cg.set_var_lit("js_" + p, self.cg.arg(p)))
        prev_scope = getattr(self, "current_scope", {})
        self.current_scope = scope
        self.compile_stmts(s, st["body"])
        self.current_scope = prev_scope

    # -- statements -----------------------------------------------------------

    def compile_stmts(self, s: Script, stmts: list[dict]):
        prev = getattr(self, "current_scope", {})
        for st in stmts:
            self.compile_stmt(s, st)
        self.current_scope = prev

    def compile_stmt(self, s: Script | None, st: dict):
        t = st.get("t")
        cg = self.cg
        if t == "block":
            self.compile_stmts(s, st["body"])
        elif t == "var":
            if st.get("init") is not None:
                self.bind_var(st["name"], st["init"])
                val = self.compile_expr(st["init"])
                s.add(cg.set_var_lit("js_" + st["name"], val.v))
            else:
                s.add(cg.set_var_lit("js_" + st["name"], N(0)))
        elif t == "expr":
            self.compile_expr_stmt_into(s, st["e"])
        elif t == "if":
            cond = self.compile_cond(st["c"])
            def then(b: Script):
                self.compile_stmts(b, st["then"])
            if st.get("else"):
                def els(b: Script):
                    self.compile_stmts(b, st["else"])
                s.add(cg.if_else(cond, then, els))
            else:
                s.add(cg.if_(cond, then))
        elif t == "for":
            if st.get("init"):
                self.compile_stmt(s, st["init"])
            cond = self.compile_cond(st["cond"]) if st.get("cond") \
                else cg.eq_(N(1), N(1))
            step = st.get("step")

            def body(b: Script):
                self.compile_stmts(b, st["body"])
                if step:
                    self.compile_expr_stmt_into(b, step)

            s.add(cg.repeat_until(cg.not_(cond), body))
        elif t == "while":
            cond = self.compile_cond(st["c"])

            def wbody(b: Script):
                self.compile_stmts(b, st["body"])

            if st.get("do"):
                s.add(cg.repeat_until(cg.not_(cond), wbody))
            else:
                s.add(cg.repeat_until(cg.not_(cond), wbody))
        elif t == "return":
            if st.get("e"):
                self.warn("function return values are not supported "
                          "(side effects only)")
            s.add(cg.stop_this())
        elif t == "break":
            self.warn("break is not supported; loop runs to completion")
        elif t == "continue":
            self.warn("continue is not supported")
        elif t == "func":
            if st.get("name"):
                self.compile_func_def(st)
        else:
            self.warn("unsupported statement: %s" % t)

    def compile_expr_stmt_into(self, s: Script, e: dict):
        t = e.get("t")
        cg = self.cg
        if t in ("pre", "post"):
            op = e["op"]
            target = e["e"]
            if target.get("t") == "name":
                var = "js_" + target["v"]
                delta = N(1) if op == "++" else N(-1)
                s.add(cg.change_var(var, delta))
                return
            self.warn("%s on non-variable ignored" % op)
            return
        if t == "assign":
            self.compile_assign(s, e)
            return
        if t == "call":
            val = self.compile_call(s, e, statement=True)
            return
        if t == "un" and e.get("op") == "-":
            self.compile_expr(e["e"])
            return
        # pure expression with no effect
        self.compile_expr(e)

    # -- assignment ------------------------------------------------------------

    def compile_assign(self, s: Script, e: dict):
        cg = self.cg
        target = e["target"]
        op = e["op"]
        tt = target.get("t")

        if tt == "name":
            name = target["v"]
            val = self.compile_expr(e["value"])
            var = "js_" + name
            if op == "=":
                s.add(cg.set_var_lit(var, val.v))
            else:
                binop = {"+=": None, "-=": "operator_subtract",
                         "*=": "operator_multiply", "/=": "operator_divide",
                         "%=": "operator_mod"}[op]
                if op == "+=" and val.stringy:
                    s.add(cg.set_var_lit(
                        var, cg.join_(cg.v(var), val.v)))
                else:
                    s.add(cg.set_var_lit(
                        var, cg.op(binop, {"NUM1": cg.v(var), "NUM2": val.v})))
            return

        if tt == "member":
            obj = target["obj"]
            prop = target["prop"]
            val = self.compile_expr(e["value"])
            # canvas context properties
            if obj.get("t") == "name" and obj["v"] in self.ctx_vars:
                self.compile_ctx_prop(s, obj["v"], prop, e["value"], val)
                return
            el = self.resolve_element(obj)
            if el is not None:
                self.compile_dom_prop(s, el, prop, val)
                return
            if (obj.get("t") == "member" and obj.get("prop") == "style"):
                inner = self.resolve_element(obj["obj"])
                if inner is not None:
                    self.compile_style_prop(s, inner, prop, val)
                    return
            self.warn("assignment to object property ignored: .%s" % prop)
            return

        if tt == "index":
            self.warn("array element assignment is not supported")
            return

        self.warn("unsupported assignment target")

    def bind_var(self, name: str, expr: dict | None) -> None:
        """Compile-time binding of element/context variables."""
        if not isinstance(expr, dict) or expr.get("t") != "call":
            return
        callee = expr.get("callee", {})
        if callee.get("t") != "member":
            return
        prop = callee.get("prop")
        args = expr.get("args", [])
        if prop == "getElementById":
            if args and args[0].get("t") == "str":
                el = self.lookup_element_by_id(args[0]["v"])
                if el is not None:
                    self.el_vars[name] = el
        elif prop == "querySelector":
            if args and args[0].get("t") == "str":
                el = self.lookup_selector(args[0]["v"])
                if el is not None:
                    self.el_vars[name] = el
        elif prop == "getContext":
            obj = callee.get("obj", {})
            if obj.get("t") == "name" and obj["v"] in self.el_vars:
                self.ctx_vars[name] = self.el_vars[obj["v"]]

    def resolve_element(self, obj: dict) -> int | None:
        t = obj.get("t")
        if t == "call":
            callee = obj.get("callee", {})
            prop = callee.get("prop")
            args = obj.get("args", [])
            if prop == "getElementById":
                if args and args[0].get("t") == "str":
                    return self.lookup_element_by_id(args[0]["v"])
            elif prop == "querySelector":
                if args and args[0].get("t") == "str":
                    return self.lookup_selector(args[0]["v"])
            return None
        if t == "name":
            return self.el_vars.get(obj["v"])
        return None

    def lookup_element_by_id(self, el_id: str) -> int | None:
        node = self.id_map.get(el_id)
        if node is None:
            return None
        return self.elem_index.get(id(node))

    def lookup_selector(self, sel: str) -> int | None:
        node = None
        if sel.startswith("#"):
            node = self.id_map.get(sel[1:])
        elif sel.startswith("."):
            lst = self.class_map.get(sel[1:], [])
            node = lst[0] if lst else None
        else:
            lst = self.tag_map.get(sel.lower(), [])
            node = lst[0] if lst else None
        if node is None:
            return None
        return self.elem_index.get(id(node))

    def compile_dom_prop(self, s: Script, el: int, prop: str, val: Val):
        cg = self.cg
        if prop in ("textContent", "innerHTML", "innerText", "value"):
            s.add(cg.call("dt %s %s", [N(el), val.v]))
            return
        if prop == "style":
            self.warn("assigning whole style object is not supported")
            return
        if prop == "onclick":
            self.warn("onclick assignment must use function reference "
                      "or function expression")
            return
        self.warn("unsupported element property: %s" % prop)

    def compile_style_prop(self, s: Script, el: int, prop: str, val: Val):
        cg = self.cg
        if prop in ("background", "backgroundColor", "borderColor"):
            raw = val
            s.add(cg.call("db %s %s", [N(el), raw.v]))
            return
        if prop == "color":
            s.add(cg.call("dc %s %s", [N(el), val.v]))
            return
        if prop == "display":
            s.add(cg.call("dh %s", [N(el)]))
            return
        self.warn("unsupported style property: %s" % prop)

    def compile_ctx_prop(self, s: Script, ctx_name: str, prop: str,
                         raw_expr, val: Val):
        cg = self.cg
        cidx = self.ctx_vars[ctx_name]
        if prop in ("fillStyle", "strokeStyle"):
            raw = raw_expr.get("v") if raw_expr.get("t") == "str" else None
            color = parse_color(raw) if raw else None
            if color:
                s.add(cg.set_var_lit("COL", S(color)))
            else:
                self.warn("dynamic fillStyle/strokeStyle is not supported; "
                          "use literal colors")
            return
        if prop == "lineWidth":
            if raw_expr.get("t") == "num":
                s.add(cg.set_var_lit("TLW", N(raw_expr["v"])))
            else:
                s.add(cg.set_var_lit("TLW", val.v))
            return
        if prop == "font":
            raw = raw_expr.get("v") if raw_expr.get("t") == "str" else ""
            import re
            m = re.search(r"(\d+(?:\.\d+)?)px", raw)
            if m:
                self._canvas_font[cidx] = float(m.group(1))
            return
        if prop in ("globalAlpha", "shadowBlur", "shadowColor",
                    "textAlign", "textBaseline", "lineCap", "lineJoin"):
            self.warn("canvas property ignored: %s" % prop)
            return
        self.warn("unsupported canvas property: %s" % prop)

    # -- expressions -----------------------------------------------------------

    def compile_cond(self, e: dict) -> str:
        t = e.get("t")
        cg = self.cg
        if t == "bin" and e["op"] in ("<", ">", "<=", ">=", "==", "!=",
                                      "===", "!==", "&&", "||"):
            return self.compile_expr(e).v
        if t == "un" and e.get("op") == "!":
            return self.compile_expr(e).v
        val = self.compile_expr(e)
        return cg.gt_(val.v, N(0))

    def compile_expr(self, e: dict) -> Val:
        t = e.get("t")
        cg = self.cg
        if t == "num":
            return Val(N(e["v"]))
        if t == "str":
            return Val(S(e["v"]), stringy=True)
        if t == "bool":
            return Val(N(1 if e["v"] else 0))
        if t == "null":
            return Val(N(0))
        if t == "name":
            name = e["v"]
            scope = getattr(self, "current_scope", {})
            if name in scope and scope[name] == "arg":
                return Val(cg.arg(name))
            return Val(cg.v("js_" + name),
                       stringy=False)
        if t == "bin":
            return self.compile_bin(e)
        if t == "un":
            v = self.compile_expr(e["e"])
            if e["op"] == "!":
                return Val(cg.not_(v.v))
            return Val(cg.sub_(N(0), v.v))
        if t == "cond":
            self.warn("ternary compiled as condition * count approximation")
            a = self.compile_expr(e["a"])
            b = self.compile_expr(e["b"])
            c = self.compile_cond(e["c"])
            return Val(cg.add_(cg.mul_(c, a.v), cg.mul_(cg.not_(c), b.v)))
        if t == "assign":
            self.warn("assignment used inside expression compiled as "
                      "statement only")
            return Val(N(0))
        if t in ("pre", "post"):
            return self.compile_expr(e["e"])
        if t == "call":
            s = Script(self.cg, None)
            val = self.compile_call(s, e)
            return val
        if t == "member":
            return self.compile_member(e)
        if t == "index":
            self.warn("array indexing is not supported")
            return Val(N(0))
        if t == "array":
            self.warn("array literals are not supported")
            return Val(N(0))
        if t == "object":
            return Val(N(0))
        if t == "new":
            return Val(N(0))
        if t == "typeof":
            return Val(S("number"))
        self.warn("unsupported expression: %s" % t)
        return Val(N(0))

    def compile_bin(self, e: dict) -> Val:
        cg = self.cg
        op = e["op"]
        l = self.compile_expr(e["l"])
        r = self.compile_expr(e["r"])
        if op == "+":
            if l.stringy or r.stringy:
                return Val(cg.join_(l.v, r.v), stringy=True)
            return Val(cg.add_(l.v, r.v))
        if op == "-":
            return Val(cg.sub_(l.v, r.v))
        if op == "*":
            return Val(cg.mul_(l.v, r.v))
        if op == "/":
            return Val(cg.div_(l.v, r.v))
        if op == "%":
            return Val(cg.mod_(l.v, r.v))
        if op == "<":
            return Val(cg.lt_(l.v, r.v))
        if op == ">":
            return Val(cg.gt_(l.v, r.v))
        if op == "<=":
            return Val(cg.not_(cg.gt_(l.v, r.v)))
        if op == ">=":
            return Val(cg.not_(cg.lt_(l.v, r.v)))
        if op in ("==", "==="):
            return Val(cg.eq_(l.v, r.v))
        if op in ("!=", "!=="):
            return Val(cg.not_(cg.eq_(l.v, r.v)))
        if op == "&&":
            return Val(cg.and_(l.v, r.v))
        if op == "||":
            return Val(cg.or_(l.v, r.v))
        self.warn("unsupported binary op %s" % op)
        return Val(N(0))

    def compile_member(self, e: dict) -> Val:
        cg = self.cg
        obj = e["obj"]
        prop = e["prop"]
        if obj.get("t") == "name" and obj["v"] == "Math":
            return self.compile_math_const(prop)
        if obj.get("t") == "name" and obj["v"] == "window":
            if prop in ("innerWidth", "width"):
                return Val(N(480))
            if prop in ("innerHeight", "height"):
                return Val(N(360))
            return Val(N(0))
        el = self.resolve_element(obj)
        if el is not None:
            self.warn("reading element property .%s is not supported" % prop)
            return Val(N(0))
        if prop == "key" and obj.get("t") == "name":
            scope = getattr(self, "current_scope", {})
            if scope.get(obj["v"]) == "arg":
                return Val(cg.v("LASTKEY"), stringy=True)
        self.warn("unsupported member access: %s" % prop)
        return Val(N(0))

    def compile_math_const(self, prop: str) -> Val:
        if prop == "PI":
            return Val(N(round(math.pi, 8)))
        if prop == "E":
            return Val(N(round(math.e, 8)))
        self.warn("unsupported Math constant: %s" % prop)
        return Val(N(0))

    # -- calls ------------------------------------------------------------

    def compile_call(self, s: Script, e: dict, statement: bool = False) -> Val:
        cg = self.cg
        callee = e.get("callee", {})
        args = e.get("args", [])
        ct = callee.get("t")

        if ct == "name":
            name = callee["v"]
            if name not in self.proc_of_func and name in self.funcs:
                self.compile_func_def(self.funcs[name])
            if name in self.proc_of_func:
                code = self.proc_of_func[name]
                vals = [self.compile_expr(a).v for a in args]
                s.add(cg.call(code, vals))
                return Val(N(0))
            if name == "alert":
                v = self.compile_expr(args[0]).v if args else S("")
                s.add(cg.say_secs(v, N(2)))
                return Val(N(0))
            if name == "requestAnimationFrame":
                return self.compile_raf(args)
            if name in ("setInterval", "setTimeout"):
                self.warn("%s treated as per-frame call" % name)
                return self.compile_raf(args)
            if name in ("parseInt", "parseFloat", "Number"):
                v = self.compile_expr(args[0]).v if args else N(0)
                return Val(v)
            if name == "String":
                v = self.compile_expr(args[0]).v if args else S("")
                return Val(v, stringy=True)
            if name in ("console_log", "log"):
                return Val(N(0))
            self.warn("unknown function: %s" % name)
            return Val(N(0))

        if ct == "member":
            prop = callee["prop"]
            obj = callee["obj"]

            if obj.get("t") == "name" and obj["v"] == "Math":
                return self.compile_math_fn(s, prop, args)

            if obj.get("t") == "name" and obj["v"] == "document":
                if prop in ("getElementById", "querySelector"):
                    if args and args[0].get("t") == "str":
                        el = (self.lookup_element_by_id(args[0]["v"])
                              if prop == "getElementById"
                              else self.lookup_selector(args[0]["v"]))
                        if el is None:
                            self.warn("element not found: %s" % args[0]["v"])
                            return Val(N(0))
                        return Val(N(el))
                    self.warn("getElementById needs a literal string")
                    return Val(N(0))
                if prop == "addEventListener":
                    self.compile_addEventListener(s, None, args)
                    return Val(N(0))
                if prop == "querySelectorAll":
                    return Val(N(0))
                self.warn("unsupported document.%s" % prop)
                return Val(N(0))

            if obj.get("t") == "name" and obj["v"] == "console":
                return Val(N(0))

            if obj.get("t") == "name" and obj["v"] == "window":
                if prop == "addEventListener":
                    self.compile_addEventListener(s, None, args)
                    return Val(N(0))
                if prop in ("requestAnimationFrame",):
                    return self.compile_raf(args)
                self.warn("unsupported window.%s" % prop)
                return Val(N(0))

            # canvas context methods: ctx.<method>()
            if obj.get("t") == "name" and obj["v"] in self.ctx_vars:
                return self.compile_canvas_method(s, obj["v"], prop, args)

            # element methods: el.addEventListener(...)
            el = self.resolve_element(obj)
            if el is not None and prop == "addEventListener":
                self.compile_addEventListener(s, el, args)
                return Val(N(0))
            if el is not None and prop in ("getContext",):
                # cv.getContext('2d') used as RHS; handled by caller assign
                return Val(N(0))
            if el is not None:
                self.warn("unsupported element method: %s" % prop)
                return Val(N(0))

            self.warn("unsupported call: .%s" % prop)
            return Val(N(0))

        self.warn("unsupported call expression")
        return Val(N(0))

    def compile_raf(self, args) -> Val:
        if args and args[0].get("t") == "name":
            name = args[0]["v"]
            if name not in self.proc_of_func and name in self.funcs:
                self.compile_func_def(self.funcs[name])
            code = self.proc_of_func.get(name)
            if code:
                if code not in self.rt.frame_procs:
                    self.rt.frame_procs.append(code)
                self.rt.report.setdefault("frame_fns", []).append(name)
            else:
                self.warn("requestAnimationFrame target not found: %s" % name)
        else:
            self.warn("requestAnimationFrame needs a named function")
        return Val(N(0))

    def compile_addEventListener(self, s: Script, el: int | None, args):
        if len(args) < 2 or args[0].get("t") != "str":
            self.warn("addEventListener needs literal event name")
            return
        event = args[0]["v"]
        fn = args[1]
        if fn.get("t") == "name":
            fname = fn["v"]
            if fname not in self.proc_of_func and fname in self.funcs:
                self.compile_func_def(self.funcs[fname])
            code = self.proc_of_func.get(fname)
        elif fn.get("t") == "func":
            self._counter += 1
            fname = "anon%d" % self._counter
            fn = dict(fn, name=fname)
            self.funcs[fname] = fn
            self.compile_func_def(fn)
            code = self.proc_of_func.get(fname)
        else:
            self.warn("addEventListener handler must be a named function")
            return
        if not code:
            return
        if event in ("click", "mousedown", "mouseup", "touchstart"):
            if el is None:
                self.warn("click listener without element ignored")
                return
            self.register_click(el, code)
        elif event in ("keydown", "keypress", "keyup"):
            self.register_keydown(code, el)
        else:
            self.warn("unsupported event: %s" % event)

    def register_click(self, el: int, proccode: str):
        box = self.rt.elem_box.get(el)
        if box is None:
            self.warn("click target has no rendered box")
            return
        self._counter += 1
        bname = "click %d" % el
        x, y, w, h = box
        self.rt.click_regions.append((round(x, 2), round(y, 2),
                                      round(x + max(w, 4), 2),
                                      round(y + max(h, 4), 2), bname))
        self.rt.click_procs[bname] = proccode

    def register_keydown(self, proccode: str, el: int | None):
        keys = self.detect_keys(proccode)
        if not keys:
            keys = ["left arrow", "right arrow", "up arrow", "down arrow",
                    "space", "enter"]
        for k in keys:
            if k not in self.rt.key_procs:
                self.rt.key_procs[k] = proccode

    def detect_keys(self, proccode: str) -> list[str]:
        """Find string literals in the handler that look like keys."""
        found = []
        for fname, fdef in self.funcs.items():
            if self.proc_of_func.get(fname) != proccode:
                continue
            self._collect_keys(fdef["body"], found)
        out = []
        for k in found:
            sk = KEYMAP_JS_TO_SCRATCH.get(k, k.lower() if len(k) == 1 else None)
            if sk and sk not in out:
                out.append(sk)
        return out

    def _collect_keys(self, stmts, out: list):
        for st in stmts:
            t = st.get("t")
            if t in ("if",):
                self._collect_expr_keys(st.get("c"), out)
                self._collect_keys(st["then"], out)
                if st.get("else"):
                    self._collect_keys(st["else"], out)
            elif t in ("for", "while", "block"):
                self._collect_keys(st.get("body", []), out)
            elif t == "expr":
                self._collect_expr_keys(st.get("e"), out)

    def _collect_expr_keys(self, e, out: list):
        if not isinstance(e, dict):
            return
        if e.get("t") == "str":
            if e["v"] in KEYMAP_JS_TO_SCRATCH or (
                    len(e["v"]) == 1 and e["v"].isalnum()):
                out.append(e["v"])
        for key in ("l", "r", "e", "c", "obj", "callee", "idx", "value"):
            if key in e:
                self._collect_expr_keys(e[key], out)
        for key in ("args", "then", "else", "body"):
            for item in e.get(key, []) if isinstance(e.get(key), list) else []:
                self._collect_expr_keys(item, out)

    # -- Math ------------------------------------------------------------

    def compile_math_fn(self, s: Script, prop: str, args) -> Val:
        cg = self.cg
        if prop in ("floor", "ceiling", "ceil", "round", "abs", "sqrt",
                    "sin", "cos", "tan", "ln", "log"):
            name = {"ceil": "ceiling", "log": "log"}.get(prop, prop)
            if not args:
                return Val(N(0))
            v = self.compile_expr(args[0]).v
            if prop in ("sin", "cos", "tan"):
                v = cg.div_(cg.mul_(v, N(RAD2DEG)), N(1))
            return Val(cg.mathop(name, v))
        if prop == "atan2":
            if len(args) < 2:
                return Val(N(0))
            y = self.compile_expr(args[0]).v
            x = self.compile_expr(args[1]).v
            self.warn("Math.atan2 approximated with atan(y/x)")
            return Val(cg.mathop("atan", cg.div_(y, x)))
        if prop == "atan" or prop == "asin" or prop == "acos":
            if not args:
                return Val(N(0))
            v = self.compile_expr(args[0]).v
            out = cg.mathop(prop, v)
            return Val(cg.div_(out, N(RAD2DEG)))
        if prop == "pow":
            if len(args) < 2:
                return Val(N(0))
            a = self.compile_expr(args[0]).v
            b = self.compile_expr(args[1]).v
            return Val(cg.mathop("e ^", cg.mul_(b, cg.mathop("ln", a))))
        if prop in ("min", "max"):
            if not args:
                return Val(N(0))
            a = self.compile_expr(args[0]).v
            if len(args) < 2:
                return Val(a)
            b = self.compile_expr(args[1]).v
            d = cg.mathop("abs", cg.sub_(a, b))
            half_sum = cg.div_(cg.add_(a, b), N(2))
            half_d = cg.div_(d, N(2))
            if prop == "min":
                return Val(cg.sub_(half_sum, half_d))
            return Val(cg.add_(half_sum, half_d))
        if prop == "random":
            return Val(cg.random_(N(0), N(1)))
        if prop == "hypot":
            self.warn("Math.hypot unsupported")
            return Val(N(0))
        self.warn("unsupported Math function: %s" % prop)
        return Val(N(0))

    # -- canvas 2D -----------------------------------------------------------

    def canvas_geo(self, cidx: int) -> dict:
        geo = self.rt.canvases.get(cidx)
        if geo is None:
            return {"ox": 0, "oy": 0, "s": 1}
        return geo

    def compile_canvas_method(self, s: Script, ctx_name: str, prop: str,
                              args) -> Val:
        cg = self.cg
        cidx = self.ctx_vars[ctx_name]
        geo = self.canvas_geo(cidx)
        ox, oy, sc = geo["ox"], geo["oy"], geo["s"]

        def pt(i):
            a = args[i] if i < len(args) else {"t": "num", "v": 0}
            v = self.compile_expr(a).v
            if a.get("t") == "num":
                return N(round(a["v"] * sc, 3))
            return cg.mul_(v, N(sc))

        def lit(i, default=0.0):
            a = args[i] if i < len(args) else {"t": "num", "v": default}
            if a.get("t") == "num":
                return a["v"] * sc
            return None

        self._set_origin(s, geo)
        size = self._canvas_font.get(cidx, 16.0)

        if prop == "fillRect":
            s.add(cg.call("cr %s %s %s %s", [pt(0), pt(1), pt(2), pt(3)]))
        elif prop == "strokeRect":
            s.add(cg.set_var_lit("COL", cg.v("COL")))
            x1, y1 = pt(0), pt(1)
            x2 = cg.add_(pt(0), pt(2))
            y2 = cg.add_(pt(1), pt(3))
            s.add(cg.call("cl %s %s %s %s", [x1, y1, x2, y1]))
            s.add(cg.call("cl %s %s %s %s", [x2, y1, x2, y2]))
            s.add(cg.call("cl %s %s %s %s", [x2, y2, x1, y2]))
            s.add(cg.call("cl %s %s %s %s", [x1, y2, x1, y1]))
        elif prop == "clearRect":
            s.add(cg.set_var_lit("COL", S(getattr(self.rt, "page_bg",
                                                  "#ffffff"))))
            s.add(cg.call("cr %s %s %s %s", [pt(0), pt(1), pt(2), pt(3)]))
        elif prop == "beginPath":
            s.add(cg.call("pc", []))
        elif prop == "moveTo":
            s.add(cg.call("cp %s %s", [pt(0), pt(1)]))
        elif prop == "lineTo":
            s.add(cg.call("cp %s %s", [pt(0), pt(1)]))
        elif prop == "closePath":
            s.add(cg.call("cpx", []))
        elif prop == "arc":
            x, y, r = lit(0, 0), lit(1, 0), lit(2, 0)
            a0 = (lit(3, 0) if lit(3) is not None else None)
            a1 = (lit(4, 2 * math.pi) if lit(4) is not None else None)
            if None not in (x, y, r):
                # static arc: emit polyline points directly
                a0v = a0 if a0 is not None else 0.0
                a1v = a1 if a1 is not None else 2 * math.pi
                steps = 12
                for i in range(steps + 1):
                    ang = a0v + (a1v - a0v) * i / steps
                    px = (x + r * math.cos(ang))
                    py = (y + r * math.sin(ang))
                    s.add(cg.call("cp %s %s", [N(round(px, 3)),
                                               N(round(py, 3))]))
            else:
                vx, vy, vr = pt(0), pt(1), pt(2)
                a0v = self.compile_expr(args[3]).v if len(args) > 3 else N(0)
                a1v = self.compile_expr(args[4]).v if len(args) > 4 \
                    else N(round(2 * math.pi * RAD2DEG, 3))
                def to_deg(v):
                    if isinstance(v, str):
                        return cg.mul_(v, N(round(RAD2DEG, 5)))
                    try:
                        return N(round(float(v[1][1]) * RAD2DEG, 4))
                    except (TypeError, ValueError, IndexError):
                        return N(0)
                s.add(cg.call("ca %s %s %s %s %s",
                              [vx, vy, vr, to_deg(a0v), to_deg(a1v)]))
        elif prop == "stroke":
            s.add(cg.call("ps", []))
        elif prop == "fill":
            s.add(cg.call("pf", []))
        elif prop == "fillText" or prop == "strokeText":
            txt = self.compile_expr(args[0]).v if args else S("")
            s.add(cg.call("t %s %s %s %s %s",
                          [txt,
                           cg.add_(cg.v("TXF"), pt(1) if len(args) > 1 else N(0)),
                           cg.add_(cg.v("TYF"), pt(2) if len(args) > 2 else N(0)),
                           N(size * sc), cg.v("COL")]))
        elif prop == "save" or prop == "restore":
            self.warn("canvas save/restore ignored")
        elif prop == "translate":
            if len(args) >= 2:
                dx = self.compile_expr(args[0]).v
                dy = self.compile_expr(args[1]).v
                s.add(cg.change_var("TXF", cg.mul_(dx, N(sc))))
                s.add(cg.change_var("TYF", cg.mul_(dy, N(sc))))
                geo["dx_dynamic"] = True
        elif prop == "rotate":
            if args:
                ang = self.compile_expr(args[0]).v
                s.add(cg.set_var_lit("TRF",
                                     cg.mul_(ang, N(round(RAD2DEG, 5)))))
        elif prop == "scale":
            self.warn("canvas scale() ignored")
        elif prop == "setTransform" or prop == "transform":
            self.warn("canvas transform matrices ignored")
        elif prop in ("measureText", "createLinearGradient",
                      "createRadialGradient", "createPattern"):
            self.warn("canvas %s unsupported" % prop)
            return Val(N(0))
        else:
            self.warn("unsupported canvas method: %s" % prop)
        return Val(N(0))

    def _set_origin(self, s: Script, geo: dict):
        """Reset the runtime transform origin to the canvas origin plus
        statically-known translation unless a dynamic translate happened."""
        if geo.get("dx_dynamic"):
            return
        if geo["ox"] or geo["oy"]:
            s.add(self.cg.set_var_lit("TXF", N(geo["ox"])))
            s.add(self.cg.set_var_lit("TYF", N(geo["oy"])))
