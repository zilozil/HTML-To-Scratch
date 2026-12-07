"""Tests for the JS tokenizer/parser and compiler wiring."""
import unittest

from h2s.jsparse import JSSyntaxError, parse_js


class TestJsParse(unittest.TestCase):
    def test_basic_program(self):
        ast = parse_js("var x = 1 + 2 * 3; if (x > 4) { x = x - 1; }")
        self.assertIsInstance(ast, list)
        self.assertEqual(ast[0]["t"], "var")

    def test_function_and_call(self):
        ast = parse_js("function go(a, b) { return a + b; } go(1, 2);")
        self.assertEqual(ast[0]["t"], "func")
        self.assertEqual(ast[0]["params"], ["a", "b"])

    def test_anonymous_function_expression(self):
        ast = parse_js("addEventListener('keydown', function (e) { run(); });")
        self.assertEqual(ast[0]["t"], "expr")
        call = ast[0]["e"]
        self.assertEqual(call["callee"]["v"], "addEventListener")
        self.assertEqual(call["args"][1]["t"], "func")
        self.assertIsNone(call["args"][1]["name"])

    def test_hex_numbers(self):
        ast = parse_js("var c = 0x66aaff;")
        self.assertEqual(ast[0]["init"]["v"], 6728447)

    def test_loops_and_members(self):
        ast = parse_js(
            "for (var i = 0; i < 10; i++) { ctx.fillRect(i, 0, 2, 2); }")
        self.assertEqual(ast[0]["t"], "for")

    def test_object_literal(self):
        ast = parse_js("new THREE.MeshBasicMaterial({color: 0x66aaff});")
        self.assertEqual(ast[0]["t"], "expr")

    def test_syntax_error_raised(self):
        with self.assertRaises(JSSyntaxError):
            parse_js("function { broken(")


if __name__ == "__main__":
    unittest.main()
