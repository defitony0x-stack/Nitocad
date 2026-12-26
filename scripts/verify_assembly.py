"""Run the assembly checks on the real CadQuery kernel:  python scripts/verify_assembly.py"""
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import cadquery as cq

import code_assembly

V = cq.Vector


def box(x, y, z, at=(0, 0, 0)):
    return cq.Solid.makeBox(x, y, z, V(*at))


def cyl(r, h, z=0):
    return cq.Solid.makeCylinder(r, h, V(0, 0, z), V(0, 0, 1))


def bayonet():
    sleeve = cyl(15, 20).cut(cyl(10.2, 20)).cut(box(5.4, 2.4, 14, (9, -1.2, 6)))     # entry slot from the top
    sleeve = sleeve.cut(cyl(13, 4.4, 6).cut(cyl(10, 4.4, 6)).intersect(box(15, 15, 4.4, (0, 0, 6))))   # quarter-turn groove
    pin = cyl(10, 30, 6).fuse(box(2.6, 2, 4, (9.8, -1, 6))).rotate(V(0, 0, 0), V(0, 0, 1), 60)
    return [sleeve, pin]


CASES = {
    "shaft in bore": ([box(30, 30, 10, (-15, -15, 0)).cut(cyl(5.2, 10)), cyl(5, 30)], "PASS"),
    "lid on open box": ([box(40, 30, 20).cut(box(36, 26, 18, (2, 2, 2))), box(40, 30, 2, (0, 0, 20.2))], "PASS"),
    "ball sealed in box": ([box(20, 20, 20).cut(box(16, 16, 16, (2, 2, 2))), box(8, 8, 8, (6, 6, 6))], "FAIL"),
    "bayonet (twist)": (bayonet(), "PASS"),
}

bad = 0
for name, (solids, want) in CASES.items():
    start = time.monotonic()
    got = code_assembly.sequence(solids, V)
    ok = got["state"] == want and all(s.isValid() for s in solids)
    bad += not ok
    print(f"{'ok ' if ok else 'BAD'} {name}: {got['state']} ({got['note']}) {time.monotonic() - start:.1f}s")
sys.exit(1 if bad else 0)
