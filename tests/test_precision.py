import json
import math
from pathlib import Path

import pytest

import code_evidence
import code_spec
import codegen_check as CC
import codegen_worker as CW
import hole_checks
import requirement_sheet
import sizing
import system_tree

ROOT = Path(__file__).resolve().parent.parent


def test_size_is_checked_tightly_on_small_and_large_parts():
    assert code_spec.check({"size_mm": [10, 10, 10]}, {"size": [10.4, 10, 10]})
    assert code_spec.check({"size_mm": [100, 200, 30000]}, {"size": [100, 200, 30100]})
    assert code_spec.check({"size_mm": [10, 10, 10]}, {"size": [10.005, 10, 10]}) == []


def test_named_axes_catch_a_swap():
    spec = code_spec.clean({"size_mm": [80, 50, 4], "size_by_axis": {"x": 80, "z": 4}})
    assert code_spec.check(spec, {"size": [80, 50, 4]}) == []
    assert len(code_spec.check(spec, {"size": [4, 50, 80]})) == 2


def _holes(points, d=6.0):
    return {"holes": [{"d": d, "n": len(points), "c": [{"axis": [0, 0, 1], "point": [x, y, 0]} for x, y in points]}],
            "min": [-40, -25, 0], "size": [80, 50, 4]}


def test_hole_positions():
    stats = _holes([(30, 15), (-30, 15), (30, -15), (-30, -15)])
    good = [{"d": 6, "n": 4, "spacing": [60, 30], "edge": 10, "at": [[30, 15, 4]]}]
    assert hole_checks.check(good, stats) == []
    assert hole_checks.check([{"d": 6, "n": 4, "spacing": [60, 20]}], stats)
    assert hole_checks.check([{"d": 6, "n": 4, "edge": 8}], stats)
    ring = _holes([(20, 0), (0, 20), (-20, 0), (0, -20)])
    assert hole_checks.check([{"d": 6, "n": 4, "bcd": 40}], ring) == []
    assert hole_checks.check([{"d": 6, "n": 4, "bcd": 45}], ring)


class Box:
    def __init__(self, lo, hi):
        self.lo, self.hi = lo, hi

    def BoundingBox(self):
        return type("B", (), dict(xmin=self.lo, ymin=0, zmin=0, xmax=self.hi, ymax=1, zmax=1))

    def intersect(self, other):
        return Box(max(self.lo, other.lo), min(self.hi, other.hi))

    def Volume(self):
        return max(0.0, self.hi - self.lo)


def test_overlap_is_found_past_piece_forty():
    solids = [Box(i * 2, i * 2 + 1) for i in range(60)]
    assert CW.check_overlaps(solids) is True
    with pytest.raises(CW.CodeError):
        CW.check_overlaps(solids + [Box(100.5, 101.5)])


def test_unfinished_overlap_check_is_not_a_pass():
    assert CW.check_overlaps([Box(0, 2), Box(2, 3)], budget_s=-1) is False


def test_evidence_lists_what_was_not_analysed():
    states = {c["check"]: c["state"] for c in code_evidence.report({}, {"valid": True}, "", "not run")}
    assert [states[n] for n in ("Fatigue", "Buckling", "Vibration", "Thermal")] == ["UNKNOWN"] * 4


def test_requirement_sheet_names_what_is_missing():
    out = requirement_sheet.sheet({"size_mm": [1, 2, 3]})
    assert "Material" in out["missing"] and "Overall size" in out["stated"]


def test_sizing():
    beam = sizing.cantilever_rect(100, 100, 10, 10, 70000)
    assert beam["stress_mpa"] == pytest.approx(60) and beam["deflection_mm"] == pytest.approx(100e6 / (3 * 70000 * 10000 / 12))
    assert sizing.euler_buckling(200000, 1000, 1000) == pytest.approx(math.pi ** 2 * 200)
    assert sizing.fit_limits(22, "H7") == (22.0, 22.021)
    assert sizing.fit_limits(8, "g6") == (7.986, 7.995)
    with pytest.raises(ValueError):
        sizing.fit_limits(600, "H7")


def test_system_tree():
    tree = json.loads((ROOT / "examples" / "wing_system.json").read_text())
    assert system_tree.verify(tree)["state"] == "UNKNOWN"            # nothing built yet
    for panel in tree["children"]:
        panel.update(mass_kg=0.15, checks=[{"state": "PASS"}])
    assert system_tree.verify(tree)["state"] == "PASS"
    tree["children"][1]["interfaces"][0]["spacing_mm"] = 50
    assert system_tree.verify(tree)["state"] == "FAIL"
    tree["children"][1]["interfaces"][0]["spacing_mm"] = 56
    tree["children"][1]["mass_kg"] = 0.3
    assert system_tree.verify(tree)["state"] == "FAIL"


@pytest.mark.parametrize("name", ["bearing_housing", "wing_panel"])
def test_examples_follow_the_code_contract(name):
    assert CC.validate((ROOT / "examples" / f"{name}.py").read_text()) == []


def test_examples_build_on_the_real_kernel():
    cq = pytest.importorskip("cadquery")
    for name, size in (("bearing_housing", [60, 40, 12]), ("wing_panel", [160, 600, None])):
        shape, _ = CW.run_build((ROOT / "examples" / f"{name}.py").read_text(), {}, cq)
        stats = CW.check_shape(shape)
        for got, want in zip(stats["size"], size):
            assert want is None or got == pytest.approx(want, abs=0.01 if name == "bearing_housing" else 4)
        if name == "bearing_housing":
            assert code_spec.check({"holes": [{"d": 5.5, "n": 4, "spacing": [46, 26], "edge": 7}]}, stats) == []
