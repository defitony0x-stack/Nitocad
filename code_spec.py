"""What the request asks for, read before any code is written, then compared with what the kernel measured."""
from __future__ import annotations

import json
from typing import Any, Callable

import code_loadcase
import hole_checks

PROMPT = """Read a request for a 3D part and list only what it states or directly fixes. Never invent a value.
Reply with one JSON object: {"size_mm": [x, y, z] or null, "size_by_axis": {"x": mm or null, "y": mm or null, "z": mm or null},
"holes": [{"d": diameter_mm, "n": count, "bcd": bolt_circle_diameter or null, "spacing": [centre_distance, ...] or null,
"edge": centre_to_side_distance or null, "at": [[x, y, z], ...] or null}],
"material": text or null, "process": text or null, "tolerances": [short text of each stated tolerance or fit], "solids": number or null,
"load": null or {"material": name, "force_n": [x, y, z], "fixed": face, "loaded": face, "min_safety_factor": number or null, "max_displacement_mm": number or null},
"extra_loads": [] or up to 3 further load cases shaped like load,
"base_on_z0": true only when the request says the base or bottom sits at Z=0, "interfaces": [short text of each stated mating feature]}.
load only when the request states the material, the force, where the part is held and where the force acts. A face is one of
minXPlanar, maxXPlanar, minYPlanar, maxYPlanar, minZPlanar, maxZPlanar, largestPlanar, cylindricalBore. Down is -Z.
size_mm is the overall bounding box of the finished part in millimetres, only when all three overall sizes follow from the request.
holes lists round holes and bores whose diameter AND count both follow from the request. solids is the number of separate
pieces, only when the request says. size_by_axis: fill an axis only when the request names it. Length is x, width is y,
height or the thickness of a flat plate is z. Skip approximate sizes ("about", "roughly"). Give bcd, spacing, edge or at
for holes only when the request states them. Convert inches and centimetres to millimetres."""


def _number(v: Any) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and 0 < v < 1e6


def clean(raw: Any) -> dict:
    spec: dict = {}
    if not isinstance(raw, dict):
        return spec
    size = raw.get("size_mm")
    if isinstance(size, list) and len(size) == 3 and all(_number(v) for v in size):
        spec["size_mm"] = sorted(float(v) for v in size)
    axes = raw.get("size_by_axis")
    if isinstance(axes, dict):
        named = {k: float(axes[k]) for k in ("x", "y", "z") if _number(axes.get(k))}
        if named:
            spec["size_by_axis"] = named
    holes = [{"d": float(h["d"]), "n": int(h["n"]), **hole_checks.positions(h)} for h in (raw.get("holes") or [])
             if isinstance(h, dict) and _number(h.get("d")) and _number(h.get("n"))]
    if holes:
        spec["holes"] = holes
    if _number(raw.get("solids")):
        spec["solids"] = int(raw["solids"])
    if raw.get("base_on_z0") is True:
        spec["base_on_z0"] = True
    faces = [str(t)[:80] for t in (raw.get("interfaces") or []) if isinstance(t, str)][:6]
    if faces:
        spec["interfaces"] = faces
    for key in ("material", "process"):
        if isinstance(raw.get(key), str) and raw[key].strip():
            spec[key] = raw[key].strip()[:80]
    tolerances = [str(t)[:80] for t in (raw.get("tolerances") or []) if isinstance(t, str)][:8]
    if tolerances:
        spec["tolerances"] = tolerances
    cases = [c for c in map(code_loadcase.clean, [raw.get("load"), *list(raw.get("extra_loads") or [])[:3]]) if c]
    if cases:
        spec["load"] = cases[0]
        if cases[1:]:
            spec["extra_loads"] = cases[1:]
    return spec


def extract(llm: Callable, prompt: str) -> dict:
    """{} when the request fixes nothing, or the AI could not say. An unreadable answer never blocks a build."""
    try:
        text = llm([{"role": "system", "content": PROMPT}, {"role": "user", "content": prompt}])
        return clean(json.loads(text[text.index("{"): text.rindex("}") + 1]))
    except Exception:  # noqa: BLE001
        return {}


def revise(llm: Callable, old: dict, change: str) -> dict:
    """The design intent after a change. {} when unsure: a stale requirement must not fail a revision."""
    ask = (f"Current requirements: {json.dumps(old)}\nChange requested: {change}\nReturn the full updated requirements. "
           "Keep what the change does not touch. Set to null anything the change alters by an unknown amount.")
    return extract(llm, ask)


def size_tolerance(mm: float) -> float:
    """How far a modelled size may sit from a stated one. CAD geometry is nominal, so this only absorbs kernel rounding:
    0.01 mm, or 10 parts in a million on very large sizes (0.3 mm on 30 m)."""
    return max(0.01, mm * 1e-5)


def check(spec: dict, stats: dict) -> list[str]:
    problems: list[str] = []
    want, got = spec.get("size_mm"), stats.get("size")
    if want and got and any(abs(w - g) > size_tolerance(w) for w, g in zip(want, sorted(got))):
        problems.append(f"Overall size is {sorted(round(g, 3) for g in got)} mm but the request fixes {want} mm.")
    for axis, w in (spec.get("size_by_axis") or {}).items():
        i = "xyz".index(axis)
        if got and abs(w - got[i]) > size_tolerance(w):
            problems.append(f"Size along {axis.upper()} is {got[i]:g} mm but the request fixes {w:g} mm.")
    if spec.get("base_on_z0") and stats.get("min") and abs(stats["min"][2]) > 0.01:
        problems.append(f"The base must sit at Z=0, measured Z={stats['min'][2]:g}.")
    problems += hole_checks.check(spec.get("holes", []), stats)
    if spec.get("solids") and stats.get("solids") and spec["solids"] != stats["solids"]:
        problems.append(f"Expected {spec['solids']} separate pieces, measured {stats['solids']}.")
    return problems
