import cadquery as cq

# Constant-chord wing panel skeleton: two tube spars through flat-profile ribs. Span along Y, chord along X.
PARAMS = {
    "span": {"default": 600, "min": 300, "max": 2000, "label": "Span", "unit": "mm"},
    "chord": {"default": 160, "min": 100, "max": 300, "label": "Chord", "unit": "mm"},
    "ribs": {"default": 7, "min": 3, "max": 20, "label": "Ribs", "int": True},
    "rib_thickness": {"default": 3, "min": 2, "max": 6, "label": "Rib thickness", "unit": "mm"},
    "spar": {"default": 8, "min": 6, "max": 10, "label": "Spar diameter", "unit": "mm"},
}


def build(p):
    c, t, span = p["chord"], p["rib_thickness"], p["span"]
    pts = [(0.02 * c, 0.035 * c), (0.1 * c, 0.065 * c), (0.3 * c, 0.08 * c), (0.6 * c, 0.055 * c), (c, 0.004 * c),
           (c, -0.004 * c), (0.6 * c, -0.03 * c), (0.3 * c, -0.045 * c), (0.1 * c, -0.04 * c), (0.02 * c, -0.025 * c)]
    spars = [(0.25 * c, 0.01 * c), (0.6 * c, 0.008 * c)]
    wing = None
    for i in range(p["ribs"]):
        y = i * (span - t) / (p["ribs"] - 1)
        rib = cq.Workplane("XZ", origin=(0, y + t, 0)).polyline(pts).close().extrude(t)
        wing = rib if wing is None else wing.union(rib)
    for x, z in spars:
        tube = cq.Workplane("XZ", origin=(0, span, 0)).center(x, z).circle(p["spar"] / 2).circle(p["spar"] / 2 - 1).extrude(span)
        wing = wing.union(tube)
    return wing
