"""Short CadQuery guidance given to the AI with every request, and a hint for the errors it hits most."""

GUIDE = """

Patterns that build reliably:
- Holes through a plate: .faces(">Z").workplane().pushPoints([(x, y), ...]).hole(d)
- Hollow box: cq.Workplane("XY").box(l, w, h).faces(">Z").shell(-wall)
- Revolved profile: draw on "XZ" with .polyline(pts).close(), then .revolve(360, (0, 0, 0), (0, 1, 0))
- Pattern round an axis: .polarArray(radius, 0, 360, n)
- Join pieces with .union and overlap them by 0.1 mm; faces that only touch may stay separate solids.
- Fillet and chamfer last, with a radius well under half the thinnest wall.
- Axes: length along X, width along Y, height (and a flat plate's thickness) along Z, unless the request says otherwise.
- Put holes exactly where stated (bolt circle, spacing, edge distance). Positions are measured.
- Sizes in the request are finished overall sizes unless it says otherwise. Every stated size, hole and count is checked by measurement.

Standard parts: `import nitoparts`, then nitoparts.spur_gear(module, teeth, width, bore), hex_bolt("M6", length), hex_nut("M6"),
washer("M6"), bearing("608"), clearance_hole("M6"), tap_drill("M6"). Use these instead of drawing your own. Each returns a
Workplane (the last two a number). Threads are not modelled.

Buildings: model at full size in millimetres with PARAMS for floors (int), footprint and floor height. Build any number of
floors asked for with a loop: slabs, walls, window and door openings, stairs and roof, unioned into one solid.

Assemblies (vehicles, engines, machines, buildings, anything with doors, wheels, lids or parts that come off): build(p)
returns a dict of named pieces, {"body": body, "door_left": door, "wheel_front_left": wheel, ...}. List the main body or frame
first. Each value is exactly one solid. Do not declare PARTS with a dict. Never union a part that comes off in real life
(door, bonnet, wheel, engine, cover) into its neighbour. Leave 0.5 to 2 mm running clearance and never let pieces overlap.
Say which way pieces pull out with a top-level EXPLODE = {"door_left": [0, 1, 0], "bonnet": [0, 0, 1.5]} using the same names.
A longer vector moves further, so give inner pieces and their covers different lengths.
A car asked for with an engine: a hollow body with an open engine bay and a separate bonnet, then separate pieces for engine
block, cylinder head, intake, exhaust and gearbox sitting inside the bay with clearance. Wheels sit in cut wheel arches.
Buildings: give each floor slab, storey of walls and the roof its own name.
When a piece is meant to move, declare above build, with piece numbers starting at 1 in dict order:
JOINTS = [{"part": 2, "type": "revolute", "origin": [0, 0, 0], "axis": [0, 0, 1], "range": [0, 360]}]
The server moves each one through its range and rejects collisions."""

_HINTS = (("StdFail_NotDone", "A fillet, chamfer or boolean could not be computed. Reduce the radius or do it on a simpler solid."),
          ("BRep_API", "The kernel could not make that shape. Check the profile is closed and does not cross itself."),
          ("validity check", "Do booleans with a small overlap, and fillet last."),
          ("no solids", "Extrude or revolve a closed profile and return the solid, not the sketch."),
          ("separate solids", "Overlap the pieces before the union."))


def hint(problems: str) -> str:
    found = [h for key, h in _HINTS if key.lower() in problems.lower()]
    return "\nHint: " + found[0] if found else ""
