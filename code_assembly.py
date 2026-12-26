"""Assembly by disassembly: take pieces out one at a time along a straight path. Reversed, that is an assembly order.

PASS proves such an order exists for the sampled paths. FAIL means no straight-line order was found (a captured piece,
or one that needs a twist, a snap or a two-part move). Tool and hand access are not checked."""
from __future__ import annotations

import time

AXES = [(1, 0, 0), (-1, 0, 0), (0, 1, 0), (0, -1, 0), (0, 0, 1), (0, 0, -1)]
MAX_PIECES, MAX_STEPS, BUDGET_S = 30, 400, 15.0


def _box(s):
    b = s.BoundingBox()
    return (b.xmin, b.ymin, b.zmin), (b.xmax, b.ymax, b.zmax)


def _near(a, b) -> bool:
    return all(a[0][i] < b[1][i] and b[0][i] < a[1][i] for i in range(3))


def _removable(mover, others, direction, vector, deadline) -> bool | None:
    """True: slides clear. False: collides. None: could not tell."""
    length = sum(c * c for c in direction) ** 0.5
    d = [c / length for c in direction]
    lo, hi = _box(mover)
    boxes = [_box(o) for o in others]
    # distance after which the mover's box has passed every other box along at least one axis
    travel = min(((max(b[1][i] for b in boxes) - lo[i]) if d[i] > 0 else (hi[i] - min(b[0][i] for b in boxes))) / abs(d[i])
                 for i in range(3) if abs(d[i]) > 1e-9)
    if travel <= 0:
        return True
    step = max(0.5 * min(hi[i] - lo[i] for i in range(3)), 0.05)     # short enough not to jump over a thin wall
    n = int(travel / step) + 1
    if n > MAX_STEPS:
        return None
    for k in range(1, n + 1):
        if time.monotonic() > deadline:
            return None
        moved = mover.translate(vector(*[c * travel * k / n for c in d]))
        box = _box(moved)
        for other, ob in zip(others, boxes):
            if _near(box, ob) and moved.intersect(other).Volume() > 1e-3:
                return False
    return True


def _two_step(mover, others, directions, vector, deadline):
    """Slide part of the way, then leave in another direction. Returns a description or None."""
    reach = max(max(_box(o)[1][i] for o in others) - min(_box(o)[0][i] for o in others) for i in range(3))
    step = max(0.5 * min(_box(mover)[1][i] - _box(mover)[0][i] for i in range(3)), 0.05)
    for d in directions:
        moved = mover
        for _ in range(min(int(reach / step), 40)):
            if time.monotonic() > deadline:
                return None
            moved = moved.translate(vector(*[c * step for c in d]))
            if any(_near(_box(moved), _box(o)) and moved.intersect(o).Volume() > 1e-3 for o in others):
                break
            if any(e != d and _removable(moved, others, e, vector, deadline) for e in directions):
                return "two moves"
    return None


def _twist(mover, others, axes, directions, vector, deadline):
    """Turn in place, then pull straight out (bayonet and keyed fits)."""
    lo, hi = _box(mover)
    centre = [(a + b) / 2 for a, b in zip(lo, hi)]
    for axis in axes:
        for sign in (1, -1):
            end = vector(*[c + a for c, a in zip(centre, axis)])
            for k in range(1, 31):                            # 3 degree steps up to 90
                if time.monotonic() > deadline:
                    return None
                turned = mover.rotate(vector(*centre), end, sign * 3 * k)
                if any(_near(_box(turned), _box(o)) and turned.intersect(o).Volume() > 1e-3 for o in others):
                    break
                if k % 5 == 0 and any(_removable(turned, others, d, vector, deadline) for d in directions):
                    return f"turn {3 * k} degrees"
    return None


def tool_access(solids, order, tools, cylinder) -> dict:
    """Is each declared tool path clear of the pieces already in place when its part goes in?"""
    if not tools:
        return {"state": "UNKNOWN", "note": "no tool paths declared"}
    try:
        for t in tools:
            body = cylinder(t["diameter"] / 2, t["length"], t["origin"], t["axis"])
            here = order[: order.index(t["part"]) + 1]
            for n in here:
                if n != t["part"] and body.intersect(solids[n - 1]).Volume() > 1e-3:
                    return {"state": "FAIL", "note": f"tool for piece {t['part']} hits piece {n}"}
    except Exception:  # noqa: BLE001
        return {"state": "UNKNOWN", "note": "tool paths could not be tested"}
    return {"state": "PASS", "note": f"{len(tools)} declared tool paths clear"}


def sealed(solids) -> tuple[int, int] | None:
    """(piece, container) when a piece sits in a closed cavity of another. No path can get it out, so no search is needed."""
    try:
        import cadquery as cq
        for n, outer in enumerate(solids, 1):
            shells = outer.Shells()
            if len(shells) < 2:
                continue
            size = lambda sh: (lambda b: b.xlen * b.ylen * b.zlen)(sh.BoundingBox())
            for shell in sorted(shells, key=size)[:-1]:               # all but the outside skin
                cavity = cq.Solid.makeSolid(shell).fix()
                lo, hi = _box(cavity)
                for m, piece in enumerate(solids, 1):
                    a, b = _box(piece)
                    if m != n and all(lo[i] <= a[i] and b[i] <= hi[i] for i in range(3)) and cavity.isInside(piece.Center()):
                        return m, n
    except Exception:  # noqa: BLE001  not proven, so fall through to the path search
        return None
    return None


def sequence(solids, vector, extra_axes=()) -> dict:
    if len(solids) > MAX_PIECES:
        return {"state": "UNKNOWN", "note": f"more than {MAX_PIECES} pieces"}
    trapped = sealed(solids)
    if trapped:
        return {"state": "FAIL", "note": f"piece {trapped[0]} is sealed inside piece {trapped[1]}"}
    left, removed, unsure, special = dict(enumerate(solids, 1)), [], False, []
    deadline = time.monotonic() + BUDGET_S
    directions = AXES + [tuple(a) for a in extra_axes] + [tuple(-c for c in a) for a in extra_axes]
    try:
        while len(left) > 1:
            unsure = False
            for number, piece in sorted(left.items(), reverse=True):
                others = [s for n, s in left.items() if n != number]
                way = None
                for d in directions:
                    free = _removable(piece, others, d, vector, deadline)
                    unsure = unsure or free is None
                    if free:
                        way = d
                        break
                if way:
                    removed.append(number)
                    del left[number]
                    break
            else:
                # nothing slides straight out: try harder moves
                for number, piece in sorted(left.items(), reverse=True):
                    others = [s for n, s in left.items() if n != number]
                    how = _two_step(piece, others, directions, vector, deadline)
                    if not how and hasattr(piece, "rotate"):
                        how = _twist(piece, others, [AXES[0], AXES[2], AXES[4], *map(tuple, extra_axes)], directions, vector, deadline)
                    if how:
                        special.append(f"piece {number}: {how}")
                        removed.append(number)
                        del left[number]
                        break
                else:
                    how = None
                if how:
                    continue
                stuck = sorted(left)
                unsure = unsure or time.monotonic() > deadline
                if unsure:
                    return {"state": "UNKNOWN", "note": f"could not finish checking pieces {stuck}"}
                return {"state": "FAIL", "note": f"no way found to separate pieces {stuck}"}
    except Exception:  # noqa: BLE001  unmeasured, never a pass
        return {"state": "UNKNOWN", "note": "the kernel could not test the paths"}
    order = list(left) + removed[::-1]
    return {"state": "PASS", "note": "; ".join(["insert in order " + ", ".join(map(str, order)), *special]), "order": order}
