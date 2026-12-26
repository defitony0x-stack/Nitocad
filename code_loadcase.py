"""A linear static check on a code-built part, run only when the request states the material, the force, where the part
is held and where it is pushed. A missing solver or an unusable load case is reported as not checked, never as a pass."""
from __future__ import annotations

from typing import Any

FACES = ("minXPlanar", "maxXPlanar", "minYPlanar", "maxYPlanar", "minZPlanar", "maxZPlanar", "largestPlanar", "cylindricalBore")


def clean(raw: Any) -> dict | None:
    if not isinstance(raw, dict):
        return None
    force = raw.get("force_n")
    ok = (isinstance(force, list) and len(force) == 3 and all(isinstance(v, (int, float)) for v in force) and any(force)
          and raw.get("fixed") in FACES and raw.get("loaded") in FACES and raw.get("fixed") != raw.get("loaded")
          and isinstance(raw.get("material"), str) and raw["material"].strip())
    if not ok:
        return None
    sf = raw.get("min_safety_factor")
    md = raw.get("max_displacement_mm")
    return {**({"max_displacement_mm": float(md)} if isinstance(md, (int, float)) and md > 0 else {}), "force_n": [float(v) for v in force], "fixed": raw["fixed"], "loaded": raw["loaded"],
            "material": raw["material"].strip(),
            "min_safety_factor": float(sf) if isinstance(sf, (int, float)) and sf >= 1 else 1.5}


def request_for(case: dict) -> dict:
    x, y, z = case["force_n"]
    return {"material": {"name": case["material"]}, "supports": [{"selector": {"strategy": case["fixed"]}}],
            "loads": [{"region": {"selector": {"strategy": case["loaded"]}}, "force": {"x": x, "y": y, "z": z, "unit": "N"}}],
            "mesh": {"elementOrder": 2}}


def check(case: dict, step: bytes, solver: Any = None) -> tuple[list[str], str]:
    """(problems to repair, one line for the person)."""
    try:
        if solver is None:
            from fea import service
            solver = service.run_static
        summary = solver(step, request_for(case))["summary"]
        ratio = summary["yieldRatio"]
    except Exception as exc:  # noqa: BLE001
        return [], f"Load check not run: {str(exc)[:160] or type(exc).__name__}."
    factor = 1 / ratio if ratio > 0 else float("inf")
    held = f"held at {case['fixed']}, loaded at {case['loaded']}, {case['material']}"
    if factor < case["min_safety_factor"]:
        return [f"Too weak: safety factor {factor:.2f} against yield, needs {case['min_safety_factor']:g} ({held})."], ""
    limit, moved = case.get("max_displacement_mm"), summary["maxDisplacementMm"]
    if limit and moved > limit:
        return [f"Too flexible: displacement {moved:.3g} mm, limit {limit:g} mm ({held})."], ""
    return [], (f"Linear static estimate: safety factor {factor:.2f} against yield, max displacement "
                f"{summary['maxDisplacementMm']:.3g} mm ({held}). Confirm these assumptions; this is not a certification.")


def check_all(cases: list[dict], step: bytes, solver: Any = None) -> tuple[list[str], str]:
    """Every stated load case on its own. One case that could not run means strength is not passed."""
    notes, missed = [], []
    for i, case in enumerate(cases, 1):
        weak, note = check(case, step, solver)
        label = f"Case {i}: " if len(cases) > 1 else ""
        if weak:
            return [label + weak[0]], ""
        (missed if note.startswith("Load check not run") else notes).append(label + note)
    return [], " ".join(missed + notes)
