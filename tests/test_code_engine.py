"""The request is read into measurable facts, the built part is compared with them, and the code engine is the default."""
from __future__ import annotations

import asyncio
import json
import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import code_review
import code_spec
import codegen_llm as CL
import codegen_worker as CW
import engine_config

CODE = 'import cadquery as cq\nPARAMS = {"a": {"default": 1, "min": 0, "max": 2}}\ndef build(p):\n    return cq.Workplane()\n'


def test_the_spec_keeps_only_usable_values():
    assert code_spec.clean({"size_mm": [50, 4, 80], "holes": [{"d": 6, "n": 4}, {"d": "x", "n": 1}], "solids": None}) == {
        "size_mm": [4, 50, 80], "holes": [{"d": 6, "n": 4}]}
    assert code_spec.clean({"size_mm": [1, 2]}) == {}
    assert code_spec.extract(lambda m: "not json", "x") == {}


def test_a_wrong_size_or_hole_count_is_caught():
    spec = {"size_mm": [4, 50, 80], "holes": [{"d": 6, "n": 4}]}
    good = {"size": [80, 50, 4], "holes": [{"d": 6.0, "n": 4}]}
    assert code_spec.check(spec, good) == []
    assert "Overall size" in code_spec.check(spec, {**good, "size": [90, 50, 4]})[0]
    assert "measured 2" in code_spec.check(spec, {**good, "holes": [{"d": 6.0, "n": 2}]})[0]
    assert code_spec.check(spec, {"size": [80, 50, 4], "holes": None}) == []          # unmeasured is not a failure


def test_a_part_that_misses_the_request_goes_back_and_is_refused_if_it_stays_wrong():
    def llm(messages):
        if messages[0]["content"] == code_spec.PROMPT:
            return '{"size_mm": [10, 10, 10], "holes": [], "solids": null}'
        return json.dumps({"summary": "s", "code": CODE})

    sizes = [[20, 10, 10], [10, 10, 10]]

    async def runner(code, o, e, library=None):
        return {"ok": True, "stats": {"solids": 1, "size": sizes.pop(0) if sizes else [20, 10, 10]}, "values": {}}

    out = asyncio.run(CL.generate("10 mm cube", llm, runner, measure=True))
    assert out["ok"] and out["attempts"] == 2
    sizes.clear()
    out = asyncio.run(CL.generate("10 mm cube", llm, runner, measure=True))
    assert not out["ok"] and "Overall size" in out["errors"][-1]


class Cube:
    def __init__(self, lo, hi):
        self.lo, self.hi = lo, hi

    def intersect(self, other):
        return Cube(max(self.lo, other.lo), min(self.hi, other.hi))

    def Volume(self):
        return max(0.0, self.hi - self.lo)


def test_separate_pieces_may_not_overlap():
    CW.check_overlaps([Cube(0, 10), Cube(10, 20)])                # touching is allowed
    try:
        CW.check_overlaps([Cube(0, 10), Cube(5, 20)])
    except CW.CodeError as e:
        assert "overlap" in str(e)
    else:
        raise AssertionError("overlapping pieces were accepted")


def test_the_review_renders_and_never_blocks_on_a_bad_answer():
    tri = [((0, 0, 0), (10, 0, 0), (0, 10, 0)), ((0, 0, 0), (0, 10, 0), (0, 0, 10))]
    stl = b"\0" * 80 + struct.pack("<I", len(tri)) + b"".join(
        struct.pack("<12fH", 0, 0, 0, *[c for v in t for c in v], 0) for t in tri)
    assert code_review.render(stl).startswith(b"\x89PNG")
    assert code_review.review(lambda m: '{"faults": ["missing hole"]}', "x", stl) == ["missing hole"]
    assert code_review.review(lambda m: "nonsense", "x", stl) == []


def test_code_is_the_default_and_can_be_rolled_back(monkeypatch):
    monkeypatch.delenv("CAD_ENGINE", raising=False)
    assert engine_config.code_first()
    monkeypatch.setenv("CAD_ENGINE", "templates")
    assert not engine_config.code_first()
    assert not engine_config.is_specialised("a gear shaped coaster")
    assert engine_config.is_specialised("a PCB for a sensor")
