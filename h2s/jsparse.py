"""JavaScript subset tokenizer + parser.

Produces a small AST for the compiler in js2scratch.py. Supports the
constructs typically found in simple canvas/web games: var/let/const,
functions, if/else, for, while, arithmetic, comparisons, logic, member
access, calls, string concat, ++/--, +=, Math.*, ternary.
"""
from __future__ import annotations


class JSSyntaxError(Exception):
    pass


KEYWORDS = {
    "var", "let", "const", "function", "if", "else", "for", "while",
    "return", "true", "false", "null", "new", "break", "continue",
    "typeof", "do",
}

PUNCT = [
    "===", "!==", "==", "!=", "<=", ">=", "&&", "||", "++", "--",
    "+=", "-=", "*=", "/=", "%=", "=>", "::",
    "{", "}", "(", ")", "[", "]", ";", ",", ".", ":", "?", "+", "-",
    "*", "/", "%", "<", ">", "=", "!", "&", "|", "^", "~",
]


class Tok:
    __slots__ = ("kind", "val", "pos")

    def __init__(self, kind, val, pos):
        self.kind = kind
        self.val = val
        self.pos = pos

    def __repr__(self):
        return "%s(%r)" % (self.kind, self.val)


def tokenize(src: str) -> list[Tok]:
    toks: list[Tok] = []
    i, n = 0, len(src)
    while i < n:
        c = src[i]
        if c in " \t\r\n":
            i += 1
            continue
        if src.startswith("//", i):
            j = src.find("\n", i)
            i = n if j < 0 else j + 1
            continue
        if src.startswith("/*", i):
            j = src.find("*/", i + 2)
            if j < 0:
                raise JSSyntaxError("unterminated comment")
            i = j + 2
            continue
        if c.isdigit() or (c == "." and i + 1 < n and src[i + 1].isdigit()):
            if c == "0" and i + 1 < n and src[i + 1] in "xX":
                j = i + 2
                while j < n and src[j] in "0123456789abcdefABCDEF":
                    j += 1
                toks.append(Tok("num", float(int(src[i:j], 16)), i))
                i = j
                continue
            j = i
            while j < n and (src[j].isdigit() or src[j] in ".eE" or
                             (src[j] in "+-" and j > i and src[j - 1] in "eE")):
                j += 1
            text = src[i:j]
            try:
                val = float(text)
            except ValueError:
                raise JSSyntaxError("bad number %r" % text)
            toks.append(Tok("num", val, i))
            i = j
            continue
        if c in "\"'":
            j = i + 1
            buf = []
            while j < n and src[j] != c:
                if src[j] == "\\" and j + 1 < n:
                    esc = src[j + 1]
                    buf.append({"n": "\n", "t": "\t", "r": "\r"}.get(esc, esc))
                    j += 2
                else:
                    buf.append(src[j])
                    j += 1
            if j >= n:
                raise JSSyntaxError("unterminated string")
            toks.append(Tok("str", "".join(buf), i))
            i = j + 1
            continue
        if c == "`":
            j = i + 1
            buf = []
            while j < n and src[j] != "`":
                if src[j] == "\\" and j + 1 < n:
                    buf.append(src[j + 1])
                    j += 2
                else:
                    buf.append(src[j])
                    j += 1
            if j >= n:
                raise JSSyntaxError("unterminated template string")
            toks.append(Tok("str", "".join(buf), i))
            i = j + 1
            continue
        if c.isalpha() or c in "_$":
            j = i
            while j < n and (src[j].isalnum() or src[j] in "_$"):
                j += 1
            word = src[i:j]
            toks.append(Tok("kw" if word in KEYWORDS else "name", word, i))
            i = j
            continue
        for p in PUNCT:
            if src.startswith(p, i):
                toks.append(Tok("punc", p, i))
                i += len(p)
                break
        else:
            raise JSSyntaxError("unexpected char %r at %d" % (c, i))
    return toks


class Parser:
    def __init__(self, src: str):
        self.toks = tokenize(src)
        self.i = 0

    def peek(self, k: int = 0) -> Tok:
        j = min(self.i + k, len(self.toks) - 1)
        return self.toks[j]

    def next(self) -> Tok:
        t = self.peek()
        self.i += 1
        return t

    def at(self, kind: str, val=None) -> bool:
        t = self.peek()
        return t.kind == kind and (val is None or t.val == val)

    def eat(self, kind: str, val=None) -> Tok | None:
        if self.at(kind, val):
            return self.next()
        return None

    def expect(self, kind: str, val=None) -> Tok:
        t = self.eat(kind, val)
        if t is None:
            raise JSSyntaxError("expected %s %r, got %r near %r" %
                                (kind, val, self.peek().kind, self.peek().val))
        return t

    # -- program ---------------------------------------------------------

    def parse_program(self) -> list[dict]:
        stmts = []
        while not self.at("eof") and self.i < len(self.toks):
            stmts.append(self.parse_statement())
        return stmts

    def parse_statement(self) -> dict:
        if self.at("punc", ";"):
            self.next()
            return {"t": "block", "body": []}
        if self.at("punc", "{"):
            self.next()
            body = self.parse_until_brace()
            return {"t": "block", "body": body}
        if self.at("kw", "var") or self.at("kw", "let") or self.at("kw", "const"):
            return self.parse_var()
        if self.at("kw", "function"):
            return self.parse_function()
        if self.at("kw", "if"):
            return self.parse_if()
        if self.at("kw", "for"):
            return self.parse_for()
        if self.at("kw", "while") or self.at("kw", "do"):
            return self.parse_while()
        if self.at("kw", "return"):
            self.next()
            expr = None
            if not self.at("punc", ";") and not self.at("punc", "}"):
                expr = self.parse_expression()
            self.eat("punc", ";")
            return {"t": "return", "e": expr}
        if self.at("kw", "break"):
            self.next()
            self.eat("punc", ";")
            return {"t": "break"}
        if self.at("kw", "continue"):
            self.next()
            self.eat("punc", ";")
            return {"t": "continue"}
        expr = self.parse_expression()
        self.eat("punc", ";")
        return {"t": "expr", "e": expr}

    def parse_until_brace(self) -> list[dict]:
        body = []
        while not self.at("punc", "}"):
            if self.i >= len(self.toks):
                break
            body.append(self.parse_statement())
        self.eat("punc", "}")
        return body

    def parse_var(self) -> dict:
        self.next()
        decls = []
        while True:
            name = self.expect("name").val
            init = None
            if self.eat("punc", "="):
                init = self.parse_assignment()
            decls.append((name, init))
            if not self.eat("punc", ","):
                break
        self.eat("punc", ";")
        if len(decls) == 1:
            return {"t": "var", "name": decls[0][0], "init": decls[0][1]}
        return {"t": "block", "body": [
            {"t": "var", "name": n, "init": i} for n, i in decls]}

    def parse_function(self) -> dict:
        self.next()
        name = self.eat("name").val if self.at("name") else None
        self.expect("punc", "(")
        params = []
        while not self.at("punc", ")"):
            params.append(self.expect("name").val)
            if not self.eat("punc", ","):
                break
        self.expect("punc", ")")
        self.expect("punc", "{")
        body = self.parse_until_brace()
        return {"t": "func", "name": name, "params": params, "body": body}

    def parse_if(self) -> dict:
        self.next()
        self.expect("punc", "(")
        cond = self.parse_expression()
        self.expect("punc", ")")
        then = [self.parse_statement()]
        els = None
        if self.at("kw", "else"):
            self.next()
            els = [self.parse_statement()]
        return {"t": "if", "c": cond, "then": then, "else": els}

    def parse_for(self) -> dict:
        self.next()
        self.expect("punc", "(")
        init = None
        if not self.at("punc", ";"):
            init = self.parse_statement()
            init = {"t": "var", "name": init["name"], "init": init["init"]} \
                if init.get("t") == "var" else init
        else:
            self.next()
        cond = None
        if not self.at("punc", ";"):
            cond = self.parse_expression()
        self.expect("punc", ";")
        step = None
        if not self.at("punc", ")"):
            step = self.parse_expression()
        self.expect("punc", ")")
        body = [self.parse_statement()]
        return {"t": "for", "init": init, "cond": cond, "step": step,
                "body": body}

    def parse_while(self) -> dict:
        dowhile = self.eat("kw", "do") is not None
        if not dowhile:
            self.next()
            self.expect("punc", "(")
            cond = self.parse_expression()
            self.expect("punc", ")")
            body = [self.parse_statement()]
            return {"t": "while", "c": cond, "body": body}
        body = [self.parse_statement()]
        self.eat("kw", "while")
        self.expect("punc", "(")
        cond = self.parse_expression()
        self.expect("punc", ")")
        self.eat("punc", ";")
        return {"t": "while", "c": cond, "body": body}

    # -- expressions -------------------------------------------------------

    def parse_expression(self) -> dict:
        return self.parse_assignment()

    def parse_assignment(self) -> dict:
        left = self.parse_ternary()
        for op in ("=", "+=", "-=", "*=", "/=", "%="):
            if self.at("punc", op):
                self.next()
                value = self.parse_assignment()
                return {"t": "assign", "op": op, "target": left, "value": value}
        return left

    def parse_ternary(self) -> dict:
        cond = self.parse_binary(0)
        if self.eat("punc", "?"):
            a = self.parse_assignment()
            self.expect("punc", ":")
            b = self.parse_assignment()
            return {"t": "cond", "c": cond, "a": a, "b": b}
        return cond

    BIN_LEVELS = [
        ["||"],
        ["&&"],
        ["==", "!=", "===", "!=="],
        ["<", ">", "<=", ">="],
        ["+", "-"],
        ["*", "/", "%"],
    ]

    def parse_binary(self, level: int) -> dict:
        if level >= len(self.BIN_LEVELS):
            return self.parse_unary()
        left = self.parse_binary(level + 1)
        while self.at("punc") and self.peek().val in self.BIN_LEVELS[level]:
            op = self.next().val
            right = self.parse_binary(level + 1)
            left = {"t": "bin", "op": op, "l": left, "r": right}
        return left

    def parse_unary(self) -> dict:
        if self.at("punc", "!") or self.at("punc", "-") or self.at("punc", "+"):
            op = self.next().val
            e = self.parse_unary()
            return {"t": "un", "op": op, "e": e}
        if self.at("kw", "typeof"):
            self.next()
            return {"t": "typeof", "e": self.parse_unary()}
        if self.at("punc", "++") or self.at("punc", "--"):
            op = self.next().val
            e = self.parse_unary()
            return {"t": "pre", "op": op, "e": e}
        e = self.parse_postfix()
        return e

    def parse_postfix(self) -> dict:
        e = self.parse_primary()
        while True:
            if self.at("punc", "."):
                self.next()
                prop = self.expect("name").val
                e = {"t": "member", "obj": e, "prop": prop}
            elif self.at("punc", "["):
                self.next()
                idx = self.parse_expression()
                self.expect("punc", "]")
                e = {"t": "index", "obj": e, "idx": idx}
            elif self.at("punc", "("):
                self.next()
                args = []
                while not self.at("punc", ")"):
                    args.append(self.parse_assignment())
                    if not self.eat("punc", ","):
                        break
                self.expect("punc", ")")
                e = {"t": "call", "callee": e, "args": args}
            elif self.at("punc", "++") or self.at("punc", "--"):
                op = self.next().val
                e = {"t": "post", "op": op, "e": e}
            else:
                break
        return e

    def parse_primary(self) -> dict:
        t = self.peek()
        if t.kind == "num":
            self.next()
            return {"t": "num", "v": t.val}
        if t.kind == "str":
            self.next()
            return {"t": "str", "v": t.val}
        if t.kind == "kw":
            if t.val in ("true", "false"):
                self.next()
                return {"t": "bool", "v": t.val == "true"}
            if t.val == "null":
                self.next()
                return {"t": "null"}
            if t.val == "new":
                self.next()
                callee = self.parse_primary()
                args = []
                if self.eat("punc", "("):
                    while not self.at("punc", ")"):
                        args.append(self.parse_assignment())
                        if not self.eat("punc", ","):
                            break
                    self.expect("punc", ")")
                return {"t": "new", "callee": callee, "args": args}
            if t.val == "function":
                return self.parse_function()
            raise JSSyntaxError("unexpected keyword %r" % t.val)
        if t.kind == "name":
            self.next()
            return {"t": "name", "v": t.val}
        if t.kind == "punc" and t.val == "(":
            self.next()
            e = self.parse_expression()
            self.expect("punc", ")")
            return e
        if t.kind == "punc" and t.val == "[":
            self.next()
            items = []
            while not self.at("punc", "]"):
                items.append(self.parse_assignment())
                if not self.eat("punc", ","):
                    break
            self.expect("punc", "]")
            return {"t": "array", "items": items}
        if t.kind == "punc" and t.val == "{":
            self.next()
            items = {}
            while not self.at("punc", "}"):
                key = self.next().val
                self.expect("punc", ":")
                items[key] = self.parse_assignment()
                if not self.eat("punc", ","):
                    break
            self.expect("punc", "}")
            return {"t": "object", "items": items}
        raise JSSyntaxError("unexpected token %r" % (t.val,))


def parse_js(src: str) -> list[dict]:
    return Parser(src).parse_program()
