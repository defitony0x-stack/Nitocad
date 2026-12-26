"""The requirement sheet: what a request fixes and what it leaves open, read before any code is written."""
from __future__ import annotations

_ITEMS = (("size_mm", "Overall size"), ("size_by_axis", "Size on named axes"), ("holes", "Holes"),
          ("interfaces", "Mating features"), ("material", "Material"), ("process", "Manufacturing process"),
          ("tolerances", "Tolerances and fits"), ("load", "Loads and supports"))


def sheet(spec: dict) -> dict:
    """{"stated": {label: value}, "missing": [labels]}. Nothing is filled in by guesswork."""
    stated = {label: spec[key] for key, label in _ITEMS if spec.get(key)}
    if spec.get("extra_loads"):
        stated["Further load cases"] = spec["extra_loads"]
    missing = [label for key, label in _ITEMS if not spec.get(key)]
    if spec.get("size_mm") or spec.get("size_by_axis"):
        missing = [m for m in missing if m not in ("Overall size", "Size on named axes")]
    return {"stated": stated, "missing": missing}
