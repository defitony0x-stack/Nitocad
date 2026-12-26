import cadquery as cq

# 608 bearing housing: 22 mm seat, 7 mm deep, four M5 clearance holes.
PARAMS = {
    "length": {"default": 60, "min": 56, "max": 120, "label": "Length", "unit": "mm"},
    "width": {"default": 40, "min": 40, "max": 80, "label": "Width", "unit": "mm"},
    "height": {"default": 12, "min": 10, "max": 30, "label": "Height", "unit": "mm"},
    "seat": {"default": 22, "min": 16, "max": 26, "label": "Bearing seat", "unit": "mm"},
    "seat_depth": {"default": 7, "min": 4, "max": 8, "label": "Seat depth", "unit": "mm"},
}


def build(p):
    body = cq.Workplane("XY").box(p["length"], p["width"], p["height"], centered=(True, True, False))
    body = body.faces(">Z").workplane().circle(p["seat"] / 2).cutBlind(-p["seat_depth"])
    body = body.faces(">Z").workplane().circle(p["seat"] / 2 - 2).cutThruAll()
    x, y = p["length"] / 2 - 7, p["width"] / 2 - 7
    pts = [(x, y), (-x, y), (x, -y), (-x, -y)]
    return body.faces(">Z").workplane().pushPoints(pts).hole(5.5)
