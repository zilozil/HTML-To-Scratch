"""Scratch 3 project (.sb3) builder.

Generates valid project.json structures: targets, blocks, inputs, fields,
mutations, costumes, and broadcasts. Pure Python standard library.
"""
from __future__ import annotations

import hashlib
import json
import os
import zipfile

BLANK_SVG = (
    '<svg xmlns="http://www.w3.org/2000/svg" width="8" height="8">'
    '<rect width="8" height="8" fill="none"/></svg>'
)


def md5ext(data: bytes, ext: str) -> tuple[str, str]:
    digest = hashlib.md5(data).hexdigest()
    return digest, digest + "." + ext


# ---------------------------------------------------------------------------
# Input value helpers.
# A "value" passed into cg inputs is one of:
#   * a python str  -> treated as a block id reference  => [2, id]
#   * a python list -> already a complete input array   => used verbatim
# ---------------------------------------------------------------------------

def num(v) -> list:
    return [1, [4, str(v)]]


def stri(v) -> list:
    return [1, [10, str(v)]]


def col(v) -> list:
    return [1, [9, str(v)]]


def angle(v) -> list:
    return [1, [8, str(v)]]


def inp(v):
    """Wrap a raw value into an input array."""
    if isinstance(v, str):
        return [2, v]
    return v


def varref(name: str, var_id: str) -> list:
    return [3, [12, name, var_id], [10, ""]]


class Script:
    """A linked chain of blocks being built top-down."""

    def __init__(self, cg: "CodeGen", first: str | None = None):
        self.cg = cg
        self.first = first
        self.last = first

    def add(self, block_id) -> str | None:
        if block_id is None:
            return None
        if self.last is not None:
            self.cg.blocks[self.last]["next"] = block_id
            self.cg.blocks[block_id]["parent"] = self.last
        else:
            self.first = block_id
        self.last = block_id
        return block_id

    def run(self, *block_ids) -> "Script":
        for bid in block_ids:
            if bid is not None:
                self.add(bid)
        return self

    def adopt(self, other: "Script") -> "Script":
        """Append another chain's blocks to this script, preserving the
        other chain's internal links."""
        if other.first is None:
            return self
        if self.last is not None:
            self.cg.blocks[self.last]["next"] = other.first
            self.cg.blocks[other.first]["parent"] = self.last
        else:
            self.first = other.first
        self.last = other.last
        return self

    def substack(self, builder) -> str:
        """Run builder(Script) in a fresh chain, return its first block id."""
        sub = Script(self.cg)
        builder(sub)
        return sub.first


class ProcDef:
    def __init__(self, proccode: str, argids: list[str], def_id: str):
        self.proccode = proccode
        self.argids = argids
        self.def_id = def_id


class CodeGen:
    """Block emitter bound to a single target."""

    def __init__(self, target: "Target"):
        self.target = target
        self.blocks = target.blocks
        self._n = 0

    # -- low level ----------------------------------------------------------

    def new_id(self) -> str:
        self._n += 1
        return "b%d_%s" % (self._n, self.target.safe_name)

    def block(self, opcode: str, inputs: dict | None = None,
              fields: dict | None = None, mutation: dict | None = None,
              shadow: bool = False, top: bool = False) -> str:
        bid = self.new_id()
        blk = {
            "opcode": opcode,
            "next": None,
            "parent": None,
            "inputs": {k: inp(v) for k, v in (inputs or {}).items()},
            "fields": fields or {},
            "shadow": shadow,
            "topLevel": top,
        }
        if top:
            blk["x"] = 0
            blk["y"] = 0
        if mutation is not None:
            blk["mutation"] = mutation
        self.blocks[bid] = blk
        for arr in blk["inputs"].values():
            for item in arr[1:]:
                if isinstance(item, str) and item in self.blocks \
                        and self.blocks[item].get("parent") is None:
                    self.blocks[item]["parent"] = bid
        return bid

    # -- scripts ------------------------------------------------------------

    def hat_flag(self) -> Script:
        bid = self.block("event_whenflagclicked", top=True)
        return Script(self, bid)

    def hat_key(self, key: str) -> Script:
        bid = self.block("event_whenkeypressed", fields={"KEY_OPTION": [key]},
                         top=True)
        return Script(self, bid)

    def hat_broadcast(self, bname: str) -> Script:
        bid = self.block("event_whenbroadcastreceived", top=True,
                         fields={"BROADCAST_OPTION": [bname,
                                                      self.target.project.broadcast(bname)]})
        return Script(self, bid)

    def script_from(self, first_id: str) -> Script:
        self.blocks[first_id]["topLevel"] = True
        self.blocks[first_id]["x"] = 0
        self.blocks[first_id]["y"] = 0
        return Script(self, first_id)

    # -- data ---------------------------------------------------------------

    def var(self, name: str, value=0) -> str:
        return self.target.var(name, value)

    def lst(self, name: str, items=None) -> str:
        return self.target.lst(name, items)

    def v(self, name: str) -> list:
        return varref(name, self.target.var(name))

    def set_var(self, name: str, value) -> str:
        return self.block("data_setvariableto",
                          inputs={"VALUE": value if isinstance(value, str) else value},
                          fields={"VARIABLE": [name, self.target.var(name)]})

    def set_var_lit(self, name: str, value) -> str:
        """set variable; value may be literal list or block id."""
        return self.block("data_setvariableto",
                          inputs={"VALUE": inp(value) if isinstance(value, str) else value},
                          fields={"VARIABLE": [name, self.target.var(name)]})

    def change_var(self, name: str, amount) -> str:
        return self.block("data_changevariableby",
                          inputs={"VALUE": amount},
                          fields={"VARIABLE": [name, self.target.var(name)]})

    # -- expressions --------------------------------------------------------

    def op(self, opcode: str, inp_map: dict, fields: dict | None = None) -> str:
        return self.block(opcode, inputs=inp_map, fields=fields)

    def add_(self, a, b) -> str:
        return self.op("operator_add", {"NUM1": a, "NUM2": b})

    def sub_(self, a, b) -> str:
        return self.op("operator_subtract", {"NUM1": a, "NUM2": b})

    def mul_(self, a, b) -> str:
        return self.op("operator_multiply", {"NUM1": a, "NUM2": b})

    def div_(self, a, b) -> str:
        return self.op("operator_divide", {"NUM1": a, "NUM2": b})

    def mod_(self, a, b) -> str:
        return self.op("operator_mod", {"NUM1": a, "NUM2": b})

    def lt_(self, a, b) -> str:
        return self.op("operator_lt", {"OPERAND1": a, "OPERAND2": b})

    def gt_(self, a, b) -> str:
        return self.op("operator_gt", {"OPERAND1": a, "OPERAND2": b})

    def eq_(self, a, b) -> str:
        return self.op("operator_equals", {"OPERAND1": a, "OPERAND2": b})

    def and_(self, a, b) -> str:
        return self.op("operator_and", {"OPERAND1": a, "OPERAND2": b})

    def or_(self, a, b) -> str:
        return self.op("operator_or", {"OPERAND1": a, "OPERAND2": b})

    def not_(self, a) -> str:
        return self.op("operator_not", {"OPERAND": a})

    def join_(self, a, b) -> str:
        return self.op("operator_join", {"STRING1": a, "STRING2": b})

    def letter_of(self, i, s) -> str:
        return self.op("operator_letter_of", {"LETTER": i, "STRING": s})

    def str_len(self, s) -> str:
        return self.op("operator_length", {"STRING": s})

    def mathop(self, name: str, a) -> str:
        return self.op("operator_mathop", {"NUM": a}, {"OPERATOR": [name]})

    def round_(self, a) -> str:
        return self.op("operator_round", {"NUM": a})

    def random_(self, a, b) -> str:
        return self.op("operator_random", {"FROM": a, "TO": b})

    def item_of(self, list_name: str, idx) -> str:
        return self.op("data_itemoflist", {"INDEX": idx},
                       {"LIST": [list_name, self.target.lst(list_name)]})

    def list_len(self, list_name: str) -> str:
        return self.op("data_lengthoflist", {},
                       {"LIST": [list_name, self.target.lst(list_name)]})

    def list_contains(self, list_name: str, item) -> str:
        return self.op("data_listcontainsitem", {"ITEM": item},
                       {"LIST": [list_name, self.target.lst(list_name)]})

    # -- statements ---------------------------------------------------------

    def setx(self, v) -> str:
        return self.block("motion_setx", {"X": v})

    def sety(self, v) -> str:
        return self.block("motion_sety", {"Y": v})

    def gotoxy(self, x, y) -> str:
        return self.block("motion_gotoxy", {"X": x, "Y": y})

    def pen_down(self) -> str:
        return self.block("pen_penDown")

    def pen_up(self) -> str:
        return self.block("pen_penUp")

    def pen_color(self, value) -> str:
        return self.block("pen_setPenColorToColor", {"COLOR": value})

    def pen_size(self, value) -> str:
        return self.block("pen_setPenSizeTo", {"SIZE": value})

    def pen_clear(self) -> str:
        return self.block("pen_clear")

    def say(self, msg) -> str:
        return self.block("looks_say", {"MESSAGE": msg})

    def say_secs(self, msg, secs) -> str:
        return self.block("looks_sayforsecs", {"MESSAGE": msg, "SECS": secs})

    def wait(self, secs) -> str:
        return self.block("control_wait", {"DURATION": secs})

    def stop_this(self) -> str:
        return self.block("control_stop", fields={"STOP_OPTION": ["this script"]},
                          mutation={"tagName": "mutation", "children": [],
                                    "hasnext": "false"})

    def broadcast(self, name: str) -> str:
        menu = self.block("event_broadcast_menu",
                          fields={"BROADCAST_OPTION": [name,
                                                       self.target.project.broadcast(name)]},
                          shadow=True)
        return self.block("event_broadcast", {"BROADCAST_INPUT": [1, menu]})

    def _sub(self, body) -> str:
        sub = Script(self)
        body(sub)
        return sub.first

    def repeat_(self, times, body) -> str:
        return self.block("control_repeat",
                          {"TIMES": times, "SUBSTACK": [2, self._sub(body)]})

    def repeat_until(self, cond, body) -> str:
        return self.block("control_repeat_until",
                          {"CONDITION": [2, cond], "SUBSTACK": [2, self._sub(body)]})

    def wait_until(self, cond) -> str:
        return self.block("control_wait_until", {"CONDITION": [2, cond]})

    def forever(self, body) -> str:
        return self.block("control_forever", {"SUBSTACK": [2, self._sub(body)]})

    def if_(self, cond, then) -> str:
        return self.block("control_if",
                          {"CONDITION": [2, cond], "SUBSTACK": [2, self._sub(then)]})

    def if_else(self, cond, then, els) -> str:
        return self.block("control_if_else",
                          {"CONDITION": [2, cond],
                           "SUBSTACK": [2, self._sub(then)],
                           "SUBSTACK2": [2, self._sub(els)]})

    # -- lists --------------------------------------------------------------

    def add_to(self, list_name: str, item) -> str:
        return self.block("data_addtolist", {"ITEM": item},
                          {"LIST": [list_name, self.target.lst(list_name)]})

    def delete_of(self, list_name: str, idx) -> str:
        return self.block("data_deleteoflist", {"INDEX": idx},
                          {"LIST": [list_name, self.target.lst(list_name)]})

    def replace_of(self, list_name: str, idx, item) -> str:
        return self.block("data_replaceitemoflist",
                          {"INDEX": idx, "ITEM": item},
                          {"LIST": [list_name, self.target.lst(list_name)]})

    def insert_at(self, list_name: str, idx, item) -> str:
        return self.block("data_insertatlist",
                          {"INDEX": idx, "ITEM": item},
                          {"LIST": [list_name, self.target.lst(list_name)]})

    def clear_list(self, list_name: str) -> str:
        return self.block("data_deletealloflist",
                          {}, {"LIST": [list_name, self.target.lst(list_name)]})

    # -- custom blocks ------------------------------------------------------

    def define(self, proccode: str, argnames: list[str],
               warp: bool = True) -> tuple[str, ProcDef]:
        argids = list(argnames)
        proto_mutation = {
            "tagName": "mutation",
            "children": [],
            "proccode": proccode,
            "argumentids": json.dumps(argids),
            "argumentnames": json.dumps(argnames),
            "argumentdefaults": json.dumps([""] * len(argnames)),
            "warp": "true" if warp else "false",
        }
        proto_inputs = {}
        proto_id = None
        # prototype first (so reporters can point at it)
        proto_id = self.block("procedures_prototype", inputs={},
                              mutation=proto_mutation, shadow=True)
        for aid, aname in zip(argids, argnames):
            rep = self.block("argument_reporter_string_number",
                             fields={"VALUE": [aname]})
            self.blocks[rep]["parent"] = proto_id
            proto_inputs[aid] = [1, rep]
        self.blocks[proto_id]["inputs"] = proto_inputs
        def_id = self.block("procedures_definition",
                            {"custom_block": [1, proto_id]}, top=True)
        self.blocks[proto_id]["parent"] = def_id
        self.target.project.procs[proccode] = argids
        return def_id, ProcDef(proccode, argids, def_id)

    def call(self, proccode: str, args: list) -> str:
        argids = self.target.project.procs[proccode]
        inputs = {}
        for i, aid in enumerate(argids):
            if i < len(args):
                val = args[i]
                inputs[aid] = inp(val) if isinstance(val, str) else val
            else:
                inputs[aid] = [1, [4, "0"]]
        return self.block("procedures_call", inputs=inputs, mutation={
            "tagName": "mutation", "children": [],
            "proccode": proccode, "argumentids": json.dumps(argids),
        })

    def arg(self, name: str) -> str:
        """Reference a custom-block argument inside its definition body."""
        return self.block("argument_reporter_string_number",
                          fields={"VALUE": [name]})


# ---------------------------------------------------------------------------

class Target:
    def __init__(self, project: "Project", name: str, is_stage: bool = False):
        self.project = project
        self.name = name
        self.is_stage = is_stage
        self.vars: dict[str, str] = {}
        self.var_values: dict[str, object] = {}
        self.lists: dict[str, str] = {}
        self.list_values: dict[str, list] = {}
        self.blocks: dict[str, dict] = {}
        self.costumes = []
        self.sounds = []
        self._ids: dict[str, str] = {}
        self.safe_name = "".join(c if c.isalnum() else "x" for c in name).lower()

    def var(self, name: str, value=0) -> str:
        if name not in self.vars:
            vid = "v%d" % (len(self.vars) + len(self.lists) + 1) + "_" + self.safe_name
            self.vars[name] = vid
            self.var_values[name] = value
        return self.vars[name]

    def lst(self, name: str, items=None) -> str:
        if name not in self.lists:
            lid = "l%d" % (len(self.vars) + len(self.lists) + 1) + "_" + self.safe_name
            self.lists[name] = lid
            self.list_values[name] = list(items or [])
        return self.lists[name]

    def add_costume_svg(self, name: str, svg: str) -> None:
        data = svg.encode("utf-8")
        asset_id, md5 = md5ext(data, "svg")
        self.project.assets[md5] = data
        self.costumes.append({
            "name": name,
            "bitmapResolution": 1,
            "dataFormat": "svg",
            "assetId": asset_id,
            "md5ext": md5,
            "rotationCenterX": 0,
            "rotationCenterY": 0,
        })

    def to_dict(self) -> dict:
        d = {
            "isStage": self.is_stage,
            "name": self.name,
            "variables": {vid: [name, self.var_values[name]]
                          for name, vid in self.vars.items()},
            "lists": {lid: [name, self.list_values[name]]
                      for name, lid in self.lists.items()},
            "broadcasts": {},
            "blocks": self.blocks,
            "comments": {},
            "currentCostume": 0,
            "costumes": self.costumes,
            "sounds": [],
            "volume": 100,
            "layerOrder": 1 if not self.is_stage else 0,
        }
        if self.is_stage:
            d.update({
                "tempo": 60,
                "videoTransparency": 50,
                "videoState": "on",
                "textToSpeechLanguage": None,
            })
        else:
            d.update({
                "visible": True,
                "x": 0,
                "y": 0,
                "size": 100,
                "direction": 90,
                "draggable": False,
                "rotationStyle": "all around",
            })
        return d


class Project:
    def __init__(self):
        self.targets: list[Target] = []
        self._broadcasts: dict[str, str] = {}
        self.procs: dict[str, list[str]] = {}
        self.assets: dict[str, bytes] = {}

    def new_target(self, name: str, is_stage: bool = False) -> Target:
        t = Target(self, name, is_stage)
        self.targets.append(t)
        return t

    def broadcast(self, name: str) -> str:
        if name not in self._broadcasts:
            self._broadcasts[name] = "bc%d" % (len(self._broadcasts) + 1)
        return self._broadcasts[name]

    def to_dict(self) -> dict:
        targets = []
        for i, t in enumerate(self.targets):
            d = t.to_dict()
            if i == 0:
                d["broadcasts"] = self._broadcasts
            targets.append(d)
        return {
            "targets": targets,
            "monitors": [],
            "extensions": ["pen"],
            "meta": {
                "semver": "3.0.0",
                "vm": "0.2.0",
                "agent": "HTML-To-Scratch (html2scratch)",
            },
        }

    def save(self, path: str) -> None:
        blob = json.dumps(self.to_dict(), separators=(",", ":")).encode("utf-8")
        svg = BLANK_SVG.encode("utf-8")
        asset_id, md5 = md5ext(svg, "svg")
        self.assets.setdefault(md5, svg)
        for t in self.targets:
            if not t.costumes:
                t.add_costume_svg("blank", BLANK_SVG)
        with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr("project.json", blob)
            for md5, data in self.assets.items():
                z.writestr(md5, data)


class ValidationError(Exception):
    pass


KNOWN_OPCODES = {
    "motion_movesteps", "motion_gotoxy", "motion_setx", "motion_sety",
    "motion_changeyby", "motion_changexby", "motion_pointindirection",
    "looks_say", "looks_sayforsecs", "looks_show", "looks_hide",
    "event_whenflagclicked", "event_whenkeypressed", "event_whenbroadcastreceived",
    "event_broadcast", "event_broadcast_menu",
    "control_forever", "control_repeat", "control_repeat_until",
    "control_wait", "control_wait_until", "control_if", "control_if_else",
    "control_stop",
    "sensing_mousex", "sensing_mousey", "sensing_mousedown",
    "sensing_keypressed", "sensing_timer", "sensing_resettimer",
    "sensing_touchingobject", "sensing_distanceto",
    "operator_add", "operator_subtract", "operator_multiply", "operator_divide",
    "operator_mod", "operator_lt", "operator_gt", "operator_equals",
    "operator_and", "operator_or", "operator_not", "operator_join",
    "operator_letter_of", "operator_length", "operator_contains",
    "operator_mathop", "operator_round", "operator_random",
    "data_variable", "data_setvariableto", "data_changevariableby",
    "data_addtolist", "data_deleteoflist", "data_deletealloflist",
    "data_itemoflist", "data_lengthoflist", "data_listcontainsitem",
    "data_replaceitemoflist", "data_insertatlist",
    "procedures_definition", "procedures_prototype", "procedures_call",
    "argument_reporter_string_number", "argument_reporter_boolean",
    "pen_clear", "pen_penDown", "pen_penUp", "pen_setPenColorToColor",
    "pen_setPenSizeTo", "pen_stamp", "pen_changePenSizeBy",
    "pen_setPenHueToNumber", "pen_setPenShadeToNumber",
}


def validate_project(proj_dict: dict) -> list[str]:
    """Structural sanity checks; raises ValidationError on fatal problems."""
    errors: list[str] = []
    targets = proj_dict.get("targets", [])
    if not targets:
        raise ValidationError("no targets")
    stage_broadcasts = next((t.get("broadcasts", {}) for t in targets
                             if t.get("isStage")), {})
    for t in targets:
        name = t.get("name", "?")
        blocks = t.get("blocks", {})
        variables = {vid for vid, _ in t.get("variables", {}).items()}
        lists = {lid for lid, _ in t.get("lists", {}).items()}
        broadcast_names = set(stage_broadcasts.keys())
        broadcast_ids = set(stage_broadcasts.values())
        for bid, blk in blocks.items():
            op = blk.get("opcode")
            if op not in KNOWN_OPCODES:
                errors.append("%s: unknown opcode %s" % (name, op))
            if op == "event_broadcast_menu" and not blk.get("shadow"):
                errors.append("%s: broadcast menu not shadow" % name)
            for key, arr in blk.get("inputs", {}).items():
                if not isinstance(arr, list) or not arr:
                    errors.append("%s/%s: bad input %s" % (name, bid, key))
                    continue
                for item in arr[1:]:
                    if isinstance(item, str) and item not in blocks:
                        errors.append("%s/%s: input %s references missing block %s"
                                      % (name, bid, key, item))
            for key, farr in blk.get("fields", {}).items():
                if key in ("VARIABLE", "LIST"):
                    ref = farr[1]
                    pool = variables if key == "VARIABLE" else lists
                    if ref not in pool:
                        errors.append("%s/%s: field %s missing ref %s"
                                      % (name, bid, key, ref))
                if key == "BROADCAST_OPTION":
                    if (len(farr) < 2 or farr[0] not in broadcast_names
                            or farr[1] not in broadcast_ids):
                        errors.append("%s/%s: bad broadcast field" % (name, bid))
            mut = blk.get("mutation")
            if op == "procedures_call":
                argids = json.loads(mut["argumentids"])
                for aid in argids:
                    if aid not in blk.get("inputs", {}):
                        errors.append("%s/%s: call missing arg %s" % (name, bid, aid))
            if op == "procedures_prototype":
                argids = json.loads(mut["argumentids"])
                for aid in argids:
                    if aid not in blk.get("inputs", {}):
                        errors.append("%s/%s: prototype missing arg %s"
                                      % (name, bid, aid))
        # linkage
        for bid, blk in blocks.items():
            nxt = blk.get("next")
            if nxt is not None:
                if nxt not in blocks:
                    errors.append("%s/%s: next missing %s" % (name, bid, nxt))
                elif blocks[nxt].get("parent") != bid:
                    errors.append("%s/%s: next/parent mismatch" % (name, bid))
            if not blk.get("topLevel") and blk.get("parent") is None:
                errors.append("%s/%s: orphan block (no parent, not top level)"
                              % (name, bid))
        for bname, bid in t.get("broadcasts", {}).items():
            if bid not in broadcast_ids or bname not in broadcast_names:
                errors.append("%s: broadcast %s unresolved" % (name, bname))
    return errors
