"""Standard parts, motion checks and load checks. Kernel-free parts run anywhere; the rest runs where CadQuery is."""
from __future__ import annotations

import asyncio
import math
import sys
import types
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import code_loadcase
import codegen_check as CC
import codegen_run as CR
import codegen_worker as CW

try:
    import cadquery  # noqa: F401
    KERNEL = True
except ImportError:
    KERNEL = False


def _parts():
    if not KERNEL:
        sys.modules.setdefault("cadquery", types.ModuleType("cadquery"))
    import nitoparts
    if not KERNEL:
        sys.modules.pop("cadquery", None)
    return nitoparts


def test_gear_outline_matches_gear_theory():
    m, z = 2.0, 20
    pts = _parts().gear_profile(m, z)
    radii = [math.hypot(*p) for p in pts]
    assert abs(max(radii) - 22) < 1e-6 and abs(min(radii) - 17.5) < 1e-6
    area = 0.5 * sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(pts, pts[1:] + pts[:1]))
    assert math.pi * 17.5 ** 2 < area < math.pi * 22 ** 2
    # tooth thickness on the pitch circle is half the circular pitch
    flank = [p for p in pts if p[1] < 0 < p[0] and abs(math.atan2(p[1], p[0])) < math.pi / z]
    a, b = min(zip(flank, flank[1:]), key=lambda s: min(abs(math.hypot(*q) - 20) for q in s))
    t = (20 - math.hypot(*a)) / (math.hypot(*b) - math.hypot(*a))
    angle = math.atan2(a[1] + t * (b[1] - a[1]), a[0] + t * (b[0] - a[0]))
    assert abs(2 * abs(angle) * 20 - math.pi * m / 2) < 0.05


def test_joints_must_be_plain_and_complete():
    good = 'JOINTS = [{"part": 2, "type": "revolute", "origin": [0, 0, 0], "axis": [0, 0, 1], "range": [0, 90]}]'
    assert CC.parse_joints(good)[0]["part"] == 2 and CC.parse_joints("x = 1") == []
    for bad in ("JOINTS = [1]", 'JOINTS = [{"part": 0}]', good.replace("[0, 0, 1]", "[0, 0, 0]"), "JOINTS = list()"):
        try:
            CC.parse_joints(bad)
        except ValueError:
            continue
        raise AssertionError(bad)


def test_a_weak_part_is_a_problem_and_a_missing_solver_is_not_a_pass():
    case = code_loadcase.clean({"material": "6061-T6", "force_n": [0, 0, -500], "fixed": "minXPlanar", "loaded": "maxXPlanar"})
    solve = lambda ratio: (lambda step, req: {"summary": {"yieldRatio": ratio, "maxDisplacementMm": 0.1}})  # noqa: E731
    assert "Too weak" in code_loadcase.check(case, b"", solve(0.9))[0][0]
    problems, note = code_loadcase.check(case, b"", solve(0.25))
    assert problems == [] and "4.00" in note

    def broken(step, req):
        raise RuntimeError("CalculiX is not installed")

    assert "not run" in code_loadcase.check(case, b"", broken)[1]
    assert code_loadcase.clean({"material": "steel", "force_n": [0, 0, 0]}) is None


HEAD = 'import cadquery as cq\nimport nitoparts\nPARAMS = {"a": {"default": 1, "min": 1, "max": 2}}\n'


def test_real_standard_parts_build():
    if not KERNEL:
        return
    for call in ('nitoparts.spur_gear(2, 20, 8, 8)', 'nitoparts.hex_bolt("M6", 20)', 'nitoparts.hex_nut("M8")',
                 'nitoparts.washer("M5")', 'nitoparts.bearing("608")'):
        r = asyncio.run(CR.run(HEAD + f"def build(p):\n    return {call}\n", {}, ()))
        assert r["ok"], (call, r.get("error"))


def test_real_motion_collision_is_refused():
    if not KERNEL:
        return
    body = ('PARTS = 2\nJOINTS = [{"part": 2, "type": "prismatic", "origin": [0, 0, 0], "axis": [1, 0, 0], "range": [0, %s]}]\n'
            'def build(p):\n    return [cq.Workplane("XY").box(10, 10, 10).translate((30, 0, 0)), cq.Workplane("XY").box(5, 5, 5)]\n')
    assert asyncio.run(CR.run(HEAD + body % 10, {}, ()))["ok"]
    r = asyncio.run(CR.run(HEAD + body % 40, {}, ()))
    assert not r["ok"] and "hits" in r["error"]
