"""A large design as a tree of systems and parts, so nothing is ever one giant model.

Node: {"id", "name", "mass_budget_kg"?, "mass_kg"? (leaf), "checks"? (leaf, the list the code builder returns),
       "interfaces"?: [{"id", ...values}], "children"?: [nodes]}
Two interfaces with the same id are the two sides of one joint and must state the same values.
Missing evidence is UNKNOWN, never PASS."""
from __future__ import annotations

import math

MAX_NODES, MAX_DEPTH = 2000, 20


class TreeError(ValueError):
    pass


def _number(v, what: str) -> float | None:
    if v is None:
        return None
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) or v < 0:
        raise TreeError(f"{what} must be a number of zero or more.")
    return float(v)


def _worst(states: list[str]) -> str:
    return "FAIL" if "FAIL" in states else "PASS" if states and all(s == "PASS" for s in states) else "UNKNOWN"


def verify(tree: dict) -> dict:
    """{"state", "mass_kg" (None while any part has no mass), "issues": [...], "nodes": {id: {"state", "mass_kg"}}}."""
    nodes: dict[str, dict] = {}
    joints: dict[str, list[tuple[str, dict]]] = {}
    issues: list[dict] = []

    def issue(state: str, node: str, note: str) -> None:
        issues.append({"state": state, "node": node, "note": note})

    def walk(node, depth: int) -> tuple[str, float | None]:
        if not isinstance(node, dict) or not isinstance(node.get("id"), str) or not node["id"].strip():
            raise TreeError("Every node needs a text id.")
        nid = node["id"]
        if nid in nodes:
            raise TreeError(f"The id {nid} is used twice.")
        if depth > MAX_DEPTH or len(nodes) >= MAX_NODES:
            raise TreeError("The tree is too large.")
        nodes[nid] = {}
        for face in node.get("interfaces") or []:
            if not isinstance(face, dict) or not isinstance(face.get("id"), str):
                raise TreeError(f"An interface on {nid} has no id.")
            joints.setdefault(face["id"], []).append((nid, {k: v for k, v in face.items() if k != "id"}))
        children = node.get("children") or []
        if children:
            results = [walk(c, depth + 1) for c in children]
            states = [s for s, _ in results]
            masses = [m for _, m in results]
            mass = None if any(m is None for m in masses) else sum(masses)
        else:
            checks = node.get("checks") or []
            states = [str(c.get("state")) for c in checks if isinstance(c, dict)] or ["UNKNOWN"]
            mass = _number(node.get("mass_kg"), f"mass_kg of {nid}")
            if not checks:
                issue("UNKNOWN", nid, "no built and checked model")
        budget = _number(node.get("mass_budget_kg"), f"mass_budget_kg of {nid}")
        if budget is not None:
            known = mass if mass is not None else sum(nodes[c["id"]]["mass_kg"] or 0 for c in children)
            if known > budget + 1e-9:
                states.append("FAIL")
                issue("FAIL", nid, f"mass {known:g} kg is over the {budget:g} kg budget")
            elif mass is None:
                states.append("UNKNOWN")
                issue("UNKNOWN", nid, "mass is incomplete")
        nodes[nid] = {"state": _worst(states), "mass_kg": mass}
        return nodes[nid]["state"], mass

    state, mass = walk(tree, 1)
    for jid, sides in joints.items():
        owners = ", ".join(n for n, _ in sides)
        if len(sides) != 2:
            issue("UNKNOWN", owners, f"interface {jid} has {len(sides)} side(s), expected 2")
        elif sides[0][1] != sides[1][1]:
            a, b = sides[0][1], sides[1][1]
            diff = sorted(k for k in {*a, *b} if a.get(k) != b.get(k))
            issue("FAIL", owners, f"interface {jid} does not match: {', '.join(diff)}")
        elif not sides[0][1]:
            issue("UNKNOWN", owners, f"interface {jid} states no values")
    state = _worst([state, *(i["state"] for i in issues)])
    return {"state": state, "mass_kg": mass, "issues": issues, "nodes": nodes}
