"""Tests for the sb3 block builder and validator."""
import json
import os
import tempfile
import unittest
import zipfile

from h2s.scratch import CodeGen, Project, Script, num, validate_project


def make_project():
    project = Project()
    stage = project.new_target("Stage", is_stage=True)
    stage.vars["SC"] = "v_sc"
    stage.var_values["SC"] = 1.0
    stage.lists["LT"] = "l_lt"
    stage.list_values["LT"] = []
    sprite = project.new_target("h2s")
    cg = CodeGen(sprite)
    cg.define("rd", [])
    hat = cg.hat_flag()
    s = Script(cg, hat.first)
    s.run(
        cg.set_var_lit("SC", num(2)),
        cg.if_(cg.gt_(cg.v("SC"), num(1)),
               lambda b: b.add(cg.set_var_lit("SC", num(0)))),
        cg.forever(lambda b: b.add(cg.call("rd", []))),
    )
    return project


class TestProjectBuilder(unittest.TestCase):
    def test_validate_clean_project(self):
        project = make_project()
        errors = validate_project(project.to_dict())
        self.assertEqual(errors, [])

    def test_block_linkage(self):
        project = make_project()
        d = project.to_dict()
        sprite = d["targets"][1]
        hat_id = next(bid for bid, blk in sprite["blocks"].items()
                      if blk["opcode"] == "event_whenflagclicked")
        hat = sprite["blocks"][hat_id]
        self.assertIsNotNone(hat["next"])
        self.assertEqual(sprite["blocks"][hat["next"]]["parent"], hat_id)

    def test_substack_parent(self):
        project = make_project()
        d = project.to_dict()
        sprite = d["targets"][1]
        blocks = sprite["blocks"]
        rep_id = next(bid for bid, blk in blocks.items()
                      if blk["opcode"] == "control_forever")
        rep = blocks[rep_id]
        first = rep["inputs"]["SUBSTACK"][1]
        self.assertEqual(blocks[first]["parent"], rep_id)

    def test_call_fills_missing_args(self):
        project = Project()
        project.new_target("Stage", is_stage=True)
        sprite = project.new_target("h2s")
        cg = CodeGen(sprite)
        cg.define("fn %s", ["a"])
        blk = cg.blocks[cg.call("fn %s", [])]
        argids = json.loads(blk["mutation"]["argumentids"])
        self.assertIn(argids[0], blk["inputs"])
        self.assertEqual(blk["inputs"][argids[0]][1], [4, "0"])

    def test_save_roundtrip(self):
        project = make_project()
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "out.sb3")
            project.save(path)
            self.assertTrue(os.path.exists(path))
            with zipfile.ZipFile(path) as z:
                names = z.namelist()
                self.assertIn("project.json", names)
                self.assertTrue(any(n.endswith(".svg") for n in names))
                data = json.loads(z.read("project.json"))
            self.assertEqual(data["extensions"], ["pen"])
            self.assertEqual(data["targets"][0]["name"], "Stage")
            self.assertEqual(validate_project(data), [])

    def test_validator_catches_missing_block(self):
        project = make_project()
        d = project.to_dict()
        sprite = d["targets"][1]
        victim = next(bid for bid, blk in sprite["blocks"].items()
                      if blk["opcode"] == "operator_gt")
        del sprite["blocks"][victim]
        errors = validate_project(d)
        self.assertTrue(any("missing block" in e for e in errors))


if __name__ == "__main__":
    unittest.main()
