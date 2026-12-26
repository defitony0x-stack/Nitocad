"""Trusted standard parts the AI's code may import. Dimensions are nominal millimetres.

Gears are true involute profiles (drawn as fine polylines), not undercut-corrected below 17 teeth.
Fastener threads are NOT modelled: a shank is a plain cylinder of the nominal diameter.
Bearings are envelopes (one solid ring of the right outside size), for fit and clearance, not for internals."""
from __future__ import annotations

import math

import cadquery as _cq

# size: (across flats, bolt head height, nut height, washer inner, washer outer, washer thickness, clearance hole, tap drill)
_METRIC = {"M3": (5.5, 2.0, 2.4, 3.2, 7, 0.5, 3.4, 2.5), "M4": (7, 2.8, 3.2, 4.3, 9, 0.8, 4.5, 3.3),
           "M5": (8, 3.5, 4.7, 5.3, 10, 1.0, 5.5, 4.2), "M6": (10, 4.0, 5.2, 6.4, 12, 1.6, 6.6, 5.0),
           "M8": (13, 5.3, 6.8, 8.4, 16, 1.6, 9.0, 6.8), "M10": (16, 6.4, 8.4, 10.5, 20, 2.0, 11.0, 8.5),
           "M12": (18, 7.5, 10.8, 13.0, 24, 2.5, 13.5, 10.2)}
# designation: (bore, outside diameter, width)
_BEARINGS = {"608": (8, 22, 7), "6000": (10, 26, 8), "6001": (12, 28, 8), "6002": (15, 32, 9), "6200": (10, 30, 9),
             "6201": (12, 32, 10), "6202": (15, 35, 11), "6203": (17, 40, 12), "6204": (20, 47, 14), "6205": (25, 52, 15)}


def _size(size: str) -> tuple:
    if size not in _METRIC:
        raise ValueError(f"Unknown size {size}. Available: {', '.join(_METRIC)}.")
    return _METRIC[size]


def clearance_hole(size: str) -> float:
    return _size(size)[6]


def tap_drill(size: str) -> float:
    return _size(size)[7]


def gear_profile(module: float, teeth: int, pressure_angle: float = 20.0, steps: int = 10) -> list[tuple[float, float]]:
    """Outline points of an external spur gear, anticlockwise. A tooth is centred on the +X axis."""
    if teeth < 6 or module <= 0 or not 14 <= pressure_angle <= 30:
        raise ValueError("A gear needs at least 6 teeth, a positive module and a pressure angle of 14 to 30 degrees.")
    a = math.radians(pressure_angle)
    r = module * teeth / 2
    rb, ra, rf = r * math.cos(a), r + module, r - 1.25 * module

    def inv(radius: float) -> float:
        t = math.acos(min(1.0, rb / radius))
        return math.tan(t) - t

    half = math.pi / (2 * teeth) + inv(r)          # half tooth angle measured at the base circle
    start = max(rb, rf)
    radii = [start + (ra - start) * i / steps for i in range(steps + 1)]
    pts: list[tuple[float, float]] = []
    for k in range(teeth):
        c = 2 * math.pi * k / teeth

        def at(radius: float, angle: float) -> tuple[float, float]:
            return (radius * math.cos(c + angle), radius * math.sin(c + angle))

        first = half - inv(start)
        pts.append(at(rf, -first))
        if start > rf:
            pts.append(at(start, -first))
        pts += [at(x, -(half - inv(x))) for x in radii[1:]]
        pts += [at(x, half - inv(x)) for x in reversed(radii)]
        if start > rf:
            pts.append(at(rf, first))
    return pts


def spur_gear(module: float, teeth: int, width: float, bore: float = 0.0, pressure_angle: float = 20.0):
    """Centred on Z, from z=0 to z=width. Two gears of one module mesh at centre distance module*(z1+z2)/2."""
    gear = _cq.Workplane("XY").polyline(gear_profile(module, teeth, pressure_angle)).close().extrude(width)
    if bore > 0:
        if bore >= module * (teeth - 2.5) - 2 * module:
            raise ValueError("The bore leaves too little material under the teeth.")
        gear = gear.cut(_cq.Workplane("XY").circle(bore / 2).extrude(width))
    return gear


def _hex(flats: float, height: float):
    return _cq.Workplane("XY").polygon(6, flats / math.cos(math.pi / 6)).extrude(height)


def hex_bolt(size: str, length: float):
    """Head below z=0, shank from z=0 up to z=length."""
    flats, head = _size(size)[0], _size(size)[1]
    shank = _cq.Workplane("XY").circle(float(size[1:]) / 2).extrude(length)
    return _hex(flats, head).translate((0, 0, -head)).union(shank)


def hex_nut(size: str):
    s = _size(size)
    return _hex(s[0], s[2]).cut(_cq.Workplane("XY").circle(float(size[1:]) / 2).extrude(s[2]))


def washer(size: str):
    s = _size(size)
    return _cq.Workplane("XY").circle(s[4] / 2).circle(s[3] / 2).extrude(s[5])


def bearing(designation: str):
    if designation not in _BEARINGS:
        raise ValueError(f"Unknown bearing {designation}. Available: {', '.join(_BEARINGS)}.")
    d, od, width = _BEARINGS[designation]
    return _cq.Workplane("XY").circle(od / 2).circle(d / 2).extrude(width)


PUBLIC = ("clearance_hole", "tap_drill", "gear_profile", "spur_gear", "hex_bolt", "hex_nut", "washer", "bearing")
