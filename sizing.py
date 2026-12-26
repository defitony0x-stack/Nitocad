"""Closed-form sizing and screening formulas. Units: N, mm, MPa, Hz.

These size a first guess and catch bad designs early. They assume uniform sections and ideal supports, and they are
not a substitute for analysis of the real part or for a design code."""
from __future__ import annotations

import math
from bisect import bisect_left

# name: (E MPa, yield MPa, density g/cm3, thermal expansion 1/K). Typical handbook values: confirm with your supplier.
MATERIALS = {"aluminium 6061-t6": (68900.0, 276.0, 2.70, 23.6e-6), "aluminium 7075-t6": (71700.0, 503.0, 2.81, 23.4e-6),
             "steel s355": (210000.0, 355.0, 7.85, 12.0e-6), "stainless 304": (193000.0, 215.0, 8.00, 17.3e-6),
             "titanium ti-6al-4v": (113800.0, 880.0, 4.43, 8.6e-6)}


def _need(*values: float) -> None:
    if not all(isinstance(v, (int, float)) and v > 0 and math.isfinite(v) for v in values):
        raise ValueError("Every input must be a positive number.")


def cantilever_rect(force: float, length: float, width: float, height: float, e: float) -> dict:
    """End load on a solid rectangular cantilever."""
    _need(force, length, width, height, e)
    i = width * height ** 3 / 12
    return {"stress_mpa": force * length * (height / 2) / i, "deflection_mm": force * length ** 3 / (3 * e * i)}


def shaft_torsion(torque_nmm: float, outer: float, inner: float = 0.0) -> float:
    """Peak shear stress in a round shaft."""
    _need(torque_nmm, outer)
    if not 0 <= inner < outer:
        raise ValueError("The bore must be smaller than the shaft.")
    return 16 * torque_nmm * outer / (math.pi * (outer ** 4 - inner ** 4))


def euler_buckling(e: float, second_moment: float, length: float, k: float = 1.0) -> float:
    """Critical axial load of a slender column, N. k: 1 pinned-pinned, 2 cantilever, 0.5 fixed-fixed."""
    _need(e, second_moment, length, k)
    return math.pi ** 2 * e * second_moment / (k * length) ** 2


def cantilever_frequency(e: float, second_moment: float, density_g_cm3: float, area: float, length: float) -> float:
    """First bending frequency of a uniform cantilever, Hz."""
    _need(e, second_moment, density_g_cm3, area, length)
    rho = density_g_cm3 * 1e-9                       # tonne/mm3, consistent with N and mm
    return 1.875104 ** 2 / (2 * math.pi * length ** 2) * math.sqrt(e * second_moment / (rho * area))


def goodman_factor(alternating: float, mean: float, endurance: float, ultimate: float) -> float:
    """Fatigue safety factor, modified Goodman. endurance must already include surface, size and reliability factors."""
    _need(alternating, endurance, ultimate)
    return 1 / (alternating / endurance + max(mean, 0.0) / ultimate)


def thermal_growth(length: float, expansion: float, delta_t: float) -> float:
    return length * expansion * delta_t


# ISO 286 limits for nominal sizes up to 500 mm, micrometres. Check against the standard before release.
_STEPS = (3, 6, 10, 18, 30, 50, 80, 120, 180, 250, 315, 400, 500)
_IT = {6: (6, 8, 9, 11, 13, 16, 19, 22, 25, 29, 32, 36, 40), 7: (10, 12, 15, 18, 21, 25, 30, 35, 40, 46, 52, 57, 63),
       8: (14, 18, 22, 27, 33, 39, 46, 54, 63, 72, 81, 89, 97)}
_G = (-2, -4, -5, -6, -7, -9, -10, -12, -14, -15, -17, -18, -20)
_K = (0, 1, 1, 1, 2, 2, 2, 3, 3, 4, 4, 4, 5)


def fit_limits(nominal: float, fit: str) -> tuple[float, float]:
    """(smallest, largest) size in mm for H6, H7, H8, h6, g6 or k6."""
    _need(nominal)
    if nominal > _STEPS[-1]:
        raise ValueError("Fit tables here stop at 500 mm.")
    i = bisect_left(_STEPS, nominal)
    if fit in ("H6", "H7", "H8"):
        low, high = 0, _IT[int(fit[1])][i]
    elif fit == "h6":
        low, high = -_IT[6][i], 0
    elif fit == "g6":
        low, high = _G[i] - _IT[6][i], _G[i]
    elif fit == "k6":
        low, high = _K[i], _K[i] + _IT[6][i]
    else:
        raise ValueError("Supported fits: H6, H7, H8, h6, g6, k6.")
    return round(nominal + low / 1000, 4), round(nominal + high / 1000, 4)
