"""Which engine builds a part. CAD_ENGINE=code (default) or templates (the rollback switch)."""
from __future__ import annotations

import os
import re

# These deliver files that solid-modelling code cannot: board manufacturing files, and building plans and elevations.
_SPECIALISED = re.compile(r"\b(pcb|circuit board|floor plans?|elevation drawings?|blueprints?|drawing set|site plan|(?:building|house) plans?|"
                          r"(?:building|architectural|construction|working) drawings?)\b", re.I)
_SPECIALISED_TYPES = {"pcb_board", "building", "imported"}


def code_first() -> bool:
    return os.environ.get("CAD_ENGINE", "code").strip().lower() != "templates"


def is_specialised(text: str = "", part_type: str | None = None) -> bool:
    return part_type in _SPECIALISED_TYPES or bool(_SPECIALISED.search(text or ""))
