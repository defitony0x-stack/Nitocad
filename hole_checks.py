"""Holes: diameter, count and position, compared with what the kernel measured.

A measured entry is {"d", "n", "c": [{"axis": [x, y, z], "point": [x, y, z]}]}, one item in "c" per hole axis. Positions
are judged across the hole axis. spacing and edge need holes that run along X, Y or Z."""
from __future__ import annotations

import itertools
import math

D_TOL = 0.011     # diameters are reported to 0.01 mm
P_TOL = 0.05


def _pos(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and 0 < v < 1e6


def positions(raw: dict) -> dict:
    """The position requirements of one hole group, cleaned."""
    out: dict = {}
    for key in ("bcd", "edge"):
        if _pos(raw.get(key)):
            out[key] = float(raw[key])
    spacing = raw.get("spacing")
    if isinstance(spacing, list) and 1 <= len(spacing) <= 2 and all(_pos(v) for v in spacing):
        out["spacing"] = [float(v) for v in spacing]
    at = raw.get("at")
    if isinstance(at, list):
        pts = [[float(c) for c in p] for p in at[:40]
               if isinstance(p, list) and len(p) == 3 and all(isinstance(c, (int, float)) for c in p)]
        if pts:
            out["at"] = pts
    return out


def _across(point, axis):
    along = sum(p * a for p, a in zip(point, axis))
    return [p - along * a for p, a in zip(point, axis)]


def _fit_centre(pts):
    """Centre of the circle through the first three points (2D). None when they are in a line."""
    (ax, ay), (bx, by), (cx, cy) = pts[:3]
    d = 2 * (ax * (by - cy) + bx * (cy - ay) + cx * (ay - by))
    if abs(d) < 1e-9:
        return None
    a, b, c = ax * ax + ay * ay, bx * bx + by * by, cx * cx + cy * cy
    return ((a * (by - cy) + b * (cy - ay) + c * (ay - by)) / d, (a * (cx - bx) + b * (ax - cx) + c * (bx - ax)) / d)


def _flat(holes):
    """(indices of the two axes across the holes, 2D centres), or None unless every hole runs along the same X, Y or Z."""
    axes = {tuple(round(abs(a), 3) for a in h["axis"]) for h in holes}
    if len(axes) != 1:
        return None
    axis = axes.pop()
    if sorted(axis) != [0, 0, 1]:
        return None
    u, v = [i for i in range(3) if not axis[i]]
    return (u, v), [(h["point"][u], h["point"][v]) for h in holes]


def check_group(want: dict, holes: list[dict], stats: dict) -> list[str]:
    name = f"the {want['d']:g} mm holes"
    out: list[str] = []
    for p in want.get("at", []):
        if not any(math.dist(_across(p, h["axis"]), _across(h["point"], h["axis"])) <= P_TOL for h in holes):
            out.append(f"No {want['d']:g} mm hole at {p}.")
    flat = _flat(holes)
    if any(k in want for k in ("bcd", "spacing", "edge")) and flat is None:
        return out + [f"Positions of {name} cannot be checked: they must all run along the same X, Y or Z axis."]
    if flat is None:
        return out
    (u, v), pts = flat
    if "bcd" in want:
        r = want["bcd"] / 2
        if len(pts) == 2:
            ok = abs(math.dist(*pts) - want["bcd"]) <= P_TOL
        else:
            centre = _fit_centre(pts) if len(pts) > 2 else None
            ok = centre is not None and all(abs(math.dist(p, centre) - r) <= P_TOL for p in pts)
        if not ok:
            out.append(f"{name.capitalize()} are not on a {want['bcd']:g} mm bolt circle.")
    if "spacing" in want:
        spans = [max(p[i] for p in pts) - min(p[i] for p in pts) for i in (0, 1)]
        if len(want["spacing"]) == 1 and len(pts) == 2:
            found = [math.dist(*pts)]
        else:
            found = sorted(s for s in spans if s > P_TOL)
        expect = sorted(want["spacing"])
        if len(expect) == 1 and len(found) == 2:     # a square pattern stated by one number
            expect = expect * 2
        if len(found) != len(expect) or any(abs(a - b) > P_TOL for a, b in zip(found, expect)):
            out.append(f"Spacing of {name} is {[round(f, 3) for f in found]} mm, expected {want['spacing']} mm.")
    if "edge" in want and stats.get("min") and stats.get("size"):
        for p in pts:
            near = min(min(c - stats["min"][i], stats["min"][i] + stats["size"][i] - c) for c, i in zip(p, (u, v)))
            if abs(near - want["edge"]) > P_TOL:
                out.append(f"A {want['d']:g} mm hole is {near:g} mm from the nearest side, expected {want['edge']:g} mm.")
                break
    return out


def check(wanted: list[dict], stats: dict) -> list[str]:
    measured = stats.get("holes")
    if measured is None:
        return []
    problems: list[str] = []
    for want in wanted:
        same = [m for m in measured if abs(m["d"] - want["d"]) <= D_TOL]
        found = sum(m["n"] for m in same)
        if found != want["n"]:
            problems.append(f"Expected {want['n']} holes of {want['d']:g} mm, measured {found}.")
            continue
        centres = [c for m in same for c in m.get("c", [])]
        if len(centres) == found:
            problems += check_group(want, centres, stats)
    return problems


def position_state(wanted: list[dict], stats: dict) -> tuple[str, str]:
    stated = [w for w in wanted if any(k in w for k in ("bcd", "spacing", "edge", "at"))]
    if not stated:
        return "UNKNOWN", "no positions stated"
    measured = stats.get("holes")
    if measured is None or not all(m.get("c") for m in measured):
        return "UNKNOWN", "not measured"
    return ("PASS", "") if len(stated) == len(wanted) else ("UNKNOWN", "only some hole groups have stated positions")
