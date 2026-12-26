# Code engine, steps 3 to 6

Rollback: set the environment variable `CAD_ENGINE=templates` and redeploy.

## Routing (code is the default)
- `/generate`, both MCP servers, automation and the CLI: paid text requests are built by code, with a normal job ID and exports.
- Chat: a new part is written as code before keyword questions or templates can claim it. No silent fallback.
- Still on their own pipelines: PCB, buildings, vehicles, mated assemblies, imports, free `/preview`, edits to existing template parts.

## Checks
- The request is read into size, hole and piece counts before code is written; the built solid is measured against them.
  A mismatch is repaired or refused. Features other than those three are not checked.
- Separate pieces may not overlap.
- Visual review runs only when `OPENAI_API_KEY` is set. It can send code back once and never approves a part.

## Not built
- Gear and fastener libraries (cq_warehouse, cq_gears) are not installed; compatibility with cadquery 2.3.1 is untested.
- Joints, motion checks and automatic load checks (FEA) for code parts.
- Billing is unchanged: a chat code build charges the full generation price at once.

## Not yet verified
Nothing here has run on a real CadQuery kernel or a real AI model. Chat routing has not run at all. Run the CI tests first.

## Follow-up: parts, motion, load checks, more routes on code
- `nitoparts`: involute spur gears, ISO metric bolts, nuts, washers (M3 to M12), common ball-bearing envelopes. No threads.
  Written here rather than installed; check the dimension tables against your supplier's standard before manufacture.
- `JOINTS`: revolute and prismatic pieces are swept through their range and collisions refused. One piece moves at a time
  (no linked chains), sampled at 25 positions.
- Load check: runs only when the request states material, force, held face and loaded face. Needs gmsh and CalculiX.
  The AI reads the faces from the request, so the person must confirm them.
- Vehicles, assemblies and edits to template parts now go to code. PCB, buildings and imports keep their pipelines.
- This replaces the "Not built" list above, except billing.
