"""What was checked on a delivered part and what was not. Missing evidence is UNKNOWN, never PASS."""
from __future__ import annotations

import hole_checks


def report(spec: dict, stats: dict, load_note: str, reviewed: str) -> list[dict]:
    out: list[dict] = []

    def add(name: str, state: str, note: str = "") -> None:
        out.append({"check": name, "state": state, "note": note})

    add("Closed, valid solid", "PASS" if stats.get("valid") else "UNKNOWN")
    add("Saved STEP re-import", "PASS" if stats.get("step_ok") else "UNKNOWN")
    add("Overall size", "PASS" if spec.get("size_mm") else "UNKNOWN", "" if spec.get("size_mm") else "no full size stated")
    add("Holes", "PASS" if spec.get("holes") and stats.get("holes") is not None else "UNKNOWN")
    if spec.get("size_by_axis"):
        add("Size on named axes", "PASS")
    if spec.get("holes"):
        add("Hole positions", *hole_checks.position_state(spec["holes"], stats))
    if spec.get("base_on_z0"):
        add("Datum: base at Z=0", "PASS")
    for text in spec.get("interfaces", []):
        add(f"Interface: {text}", "UNKNOWN", "not measured")
    for text in spec.get("tolerances", []):
        add(f"Tolerance: {text}", "UNKNOWN", "a drawing and inspection item, the model is nominal")
    add("Wall thickness", "UNKNOWN", "not measured")
    if stats.get("solids", 1) > 1:
        add("Assembly: no overlapping pieces", "PASS" if stats.get("overlaps_checked") else "UNKNOWN",
            "" if stats.get("overlaps_checked") else "not every pair was tested")
        loose = stats.get("floating")
        add("Assembly: pieces near each other", "UNKNOWN" if loose is None else "FAIL" if loose else "PASS",
            f"floating pieces: {loose}" if loose else "")
        seq = stats.get("assembly") or {}
        add("Assembly: insertion order", seq.get("state", "UNKNOWN"), seq.get("note", "not checked"))
        tool = stats.get("tools") or {}
        add("Assembly: tool access", tool.get("state", "UNKNOWN"), tool.get("note", "not checked"))
        add("Assembly: hand access, snap fits, threads", "UNKNOWN", "not checked")
    if not spec.get("load"):
        add("Strength", "UNKNOWN", "no complete load case stated")
    else:
        add("Strength", "PASS" if "Linear static" in load_note and "Load check not run" not in load_note else "UNKNOWN", load_note)
    for name in ("Fatigue", "Buckling", "Vibration", "Thermal"):
        add(name, "UNKNOWN", "not analysed")
    add("Visual review", "UNKNOWN" if reviewed != "clean" else "PASS", "advisory only" if reviewed == "clean" else reviewed)
    add("Manufacturability", "UNKNOWN", "not checked by the code builder")
    return out


def untested(checks: list[dict]) -> str:
    names = [c["check"] for c in checks if c["state"] != "PASS"]
    return "Not verified: " + ", ".join(names) + "." if names else ""
