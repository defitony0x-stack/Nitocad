"""Runs inside the restricted subprocess started by codegen_run.py. Usage: codegen_worker.py <workdir>

Reads <workdir>/job.json {"source", "overrides", "exports"}, runs the model's `build(p)`, and writes out.stl (always),
out.step / out.brep (if asked for) and result.json. Messages written to result.json are shown to people and fed back to
the model, so they never contain file paths: a failure inside the model's code is reported as `line N: <message>`.

Layers here (the process limits set by the parent are the real boundary):
  1. the source is validated again, never trusting the parent (codegen_check.validate)
  2. the code runs with a small allowlist of builtins and an import hook that only hands out `cadquery` and `math`
  3. the `cadquery` module the code sees has its file / interpreter-facing submodules removed
"""
from __future__ import annotations

import json
import math
import sys
import time
import traceback
import types
from pathlib import Path

import code_assembly
import codegen_check as CC
import codegen_sandbox

MAX_SOLIDS = 500
MAX_FACES = 200_000
MAX_DIAGONAL_MM = 1_000_000.0
MIN_DIAGONAL_MM = 0.05


class CodeError(Exception):
    """A problem with the model's code or its output. The message is safe to show and to feed back to the model."""


def done(work: Path, ok: bool, **kw) -> None:
    (work / "result.json").write_text(json.dumps({"ok": ok, **kw}))
    sys.exit(0 if ok else 2)


def safe_cadquery(cq) -> types.ModuleType:
    """A copy of the cadquery module without the names that read or write files or reach interpreter internals."""
    m = types.ModuleType("cadquery")
    for k, v in vars(cq).items():
        if k.startswith("_") or k in CC.HIDDEN_CQ_NAMES:
            continue
        setattr(m, k, v)
    return m


def namespace(cq) -> dict:
    scq = safe_cadquery(cq)
    allowed = {"cadquery": scq, "math": math}
    try:
        import nitoparts
        public = types.ModuleType("nitoparts")                  # only the functions, never the module's own globals
        for name in nitoparts.PUBLIC:
            setattr(public, name, getattr(nitoparts, name))
        allowed["nitoparts"] = public
    except ImportError:                                          # no kernel here: the import is simply refused
        pass

    def guarded_import(name, globals=None, locals=None, fromlist=(), level=0):      # noqa: A002
        if level or name not in allowed:
            raise ImportError(f"import of '{name}' is not allowed")
        return allowed[name]

    import builtins
    safe = {k: getattr(builtins, k) for k in CC.SAFE_BUILTINS if hasattr(builtins, k) and k != "print"}
    safe["print"] = lambda *a, **k: None
    safe["__import__"] = guarded_import
    return {"__builtins__": safe, "__name__": "model"}


def coerce_params(meta: dict, overrides: dict) -> dict:
    """Parameter values to build with: defaults, then overrides. Unknown names and out-of-range values are errors."""
    unknown = sorted(set(overrides) - set(meta))
    if unknown:
        raise CodeError(f"Unknown parameter(s): {', '.join(unknown)}.")
    values: dict = {}
    for name, m in meta.items():
        v = overrides.get(name, m["default"])
        if isinstance(v, bool) or not isinstance(v, (int, float)) or v != v:
            raise CodeError(f"Parameter '{name}' must be a number.")
        if not m["min"] <= v <= m["max"]:
            raise CodeError(f"Parameter '{name}' must be between {m['min']} and {m['max']}.")
        values[name] = int(round(v)) if m.get("int") else v
    return values


def _user_line(exc: BaseException) -> int | None:
    line = None
    for fr in traceback.extract_tb(exc.__traceback__):
        if fr.filename == "<model_code>":
            line = fr.lineno
    return line


def load_library(work: Path, library: dict, cq) -> dict:
    """Import each library STEP file (a file in the work folder, never a path from the model) as a Workplane centred on the origin.
    Parts are in millimetres; `scale` multiplies them (for example 25.4 for a file in inches)."""
    out: dict = {}
    for name, spec in (library or {}).items():
        fname = str(spec.get("file", ""))
        if not CC._PARAM_NAME.match(name) or "/" in fname or "\\" in fname or ".." in fname:
            raise CodeError(f"Library part '{name}' is not valid.")
        path = work / fname
        try:
            objs = cq.importers.importStep(str(path)).vals()
            shape = objs[0] if len(objs) == 1 else cq.Compound.makeCompound(objs)
            scale = float(spec.get("scale", 1.0))
            if scale != 1.0:
                shape = shape.scale(scale)
            c = shape.BoundingBox().center
            shape = shape.translate(cq.Vector(-c.x, -c.y, -c.z))
        except Exception:                                                    # noqa: BLE001
            raise CodeError(f"The library part for '{name}' could not be read as a solid.") from None
        if not shape.Solids():
            raise CodeError(f"The library part for '{name}' has no solids.")
        out[name] = cq.Workplane("XY").newObject([shape])
    return out


def run_build(source: str, overrides: dict, cq, lib: dict | None = None, names: list | None = None):
    """Validate, execute and return (shape, parameter_values). Raises CodeError with a plain message."""
    problems = CC.validate(source)
    if problems:
        raise CodeError(" ".join(problems[:4]))
    meta = CC.parse_params(source)
    values = coerce_params(meta, overrides)
    ns = namespace(cq)
    try:
        exec(compile(source, "<model_code>", "exec"), ns)                    # noqa: S102  - validated, limited, sandboxed
        build = ns.get("build")
        if not callable(build):
            raise CodeError("`build` is not a function.")
        result = build(dict(values), lib or {}) if CC.parse_library(source) else build(dict(values))
    except CodeError:
        raise
    except MemoryError:
        raise CodeError("The model used too much memory. Use simpler geometry.") from None
    except RecursionError:
        raise CodeError("The code recursed too deeply.") from None
    except BaseException as e:                                               # noqa: BLE001
        if isinstance(e, (KeyboardInterrupt, SystemExit)):
            raise
        line = _user_line(e)
        where = f"line {line}: " if line else ""
        raise CodeError(f"{where}{type(e).__name__}: {str(e)[:240]}") from None
    if isinstance(result, dict):                                    # named pieces: {"door_left": solid, ...}
        pieces = []
        for name, item in result.items():
            piece = to_shape(item, cq)
            if not isinstance(name, str) or not name.strip():
                raise CodeError("Piece names must be text.")
            if len(piece.Solids()) != 1:
                raise CodeError(f"Piece '{name}' must be exactly one solid, it has {len(piece.Solids())}. Union what belongs together "
                                "or give each solid its own name.")
            pieces.append(piece)
            if names is not None:
                names.append(name.strip()[:60])
        result = pieces
    return to_shape(result, cq), values


def to_shape(result, cq):
    """One Compound from a Workplane, Shape, Assembly, or a list / tuple of those."""
    items = list(result) if isinstance(result, (list, tuple)) else [result]
    shapes = []
    for it in items:
        if isinstance(it, cq.Workplane):
            shapes.extend(v for v in it.vals() if isinstance(v, cq.Shape))
        elif isinstance(it, cq.Shape):
            shapes.append(it)
        elif isinstance(it, cq.Assembly):
            shapes.append(it.toCompound())
        else:
            raise CodeError("build(p) must return a cq.Workplane, a cq.Shape, or a list of them.")
    if not shapes:
        raise CodeError("build(p) returned nothing. The workplane stack is empty.")
    return shapes[0] if len(shapes) == 1 else cq.Compound.makeCompound(shapes)


def round_holes(shape) -> list[dict] | None:
    """[{"d": diameter, "n": count}] for inward-facing cylinders, one per axis. None when the kernel cannot be asked."""
    try:
        from OCP.BRepAdaptor import BRepAdaptor_Surface
        from OCP.GeomAbs import GeomAbs_Cylinder
        from OCP.TopAbs import TopAbs_REVERSED

        seen = set()
        for face in shape.Faces():
            surf = BRepAdaptor_Surface(face.wrapped)
            if surf.GetType() != GeomAbs_Cylinder or face.wrapped.Orientation() != TopAbs_REVERSED:
                continue
            cyl = surf.Cylinder()
            loc, d = cyl.Axis().Location(), cyl.Axis().Direction()
            axis = (d.X(), d.Y(), d.Z())
            if next((c for c in axis if abs(c) > 1e-9), 1.0) < 0:
                axis = tuple(-c for c in axis)
            point = (loc.X(), loc.Y(), loc.Z())
            along = sum(p * c for p, c in zip(point, axis))
            foot = tuple(round(p - along * c, 2) + 0.0 for p, c in zip(point, axis))
            seen.add((round(2 * cyl.Radius(), 2), tuple(round(c, 4) + 0.0 for c in axis), foot))
        sizes = [k[0] for k in seen]
        return [{"d": d, "n": sizes.count(d),
                 "c": [{"axis": list(a), "point": list(f)} for s, a, f in sorted(seen) if s == d]} for d in sorted(set(sizes))]
    except Exception:  # noqa: BLE001  unmeasured, not zero
        return None


PAIR_BUDGET_S = 10.0


def _boxes(solids) -> list:
    out = []
    for s in solids:
        try:
            b = s.BoundingBox()
            out.append((b.xmin, b.ymin, b.zmin, b.xmax, b.ymax, b.zmax))
        except Exception:  # noqa: BLE001  no box: the pair is always tested exactly
            out.append(None)
    return out


def _apart(a, b, gap: float = 0.0) -> bool:
    return a is not None and b is not None and any(a[i] > b[i + 3] + gap or b[i] > a[i + 3] + gap for i in range(3))


def check_overlaps(solids, budget_s: float = PAIR_BUDGET_S, names: list | None = None) -> bool:
    """Separate pieces must not occupy the same space. Every pair is looked at; boxes rule most out cheaply.
    Returns False when time ran out before all pairs were tested, which is reported as not checked."""
    boxes, stop = _boxes(solids), time.monotonic() + budget_s
    label = (lambda i: names[i]) if names else (lambda i: str(i + 1))
    hits: list[str] = []
    done_all = True
    for i, a in enumerate(solids):
        for j in range(i + 1, len(solids)):
            if _apart(boxes[i], boxes[j]):
                continue
            if time.monotonic() > stop or len(hits) >= 8:
                done_all = False
                break
            if hasattr(a, "intersect") and a.intersect(solids[j]).Volume() > 1e-3:
                hits.append(f"{label(i)} and {label(j)}")
    if hits:                                             # every clash at once, so one repair can fix them all
        raise CodeError(f"These pieces overlap each other: {'; '.join(hits)}. Separate pieces need clearance "
                        "(cut a pocket, bay or wheel arch), or union them into one.")
    return done_all


def floating_pieces(solids, reach: float = 1.0, budget_s: float = PAIR_BUDGET_S) -> list[int] | None:
    """Piece numbers not within `reach` mm of the group holding piece 1. None when not measured."""
    try:
        boxes, stop = _boxes(solids), time.monotonic() + budget_s
        seen, todo = {0}, [0]
        while todo:
            i = todo.pop()
            for k, b in enumerate(solids):
                if k in seen or _apart(boxes[i], boxes[k], reach):
                    continue
                if time.monotonic() > stop:
                    return None
                if solids[i].distance(b) <= reach:
                    seen.add(k)
                    todo.append(k)
        return [k + 1 for k in range(len(solids)) if k not in seen]
    except Exception:  # noqa: BLE001
        return None


def check_step(shape, stats: dict, work: Path, cq) -> None:
    """Check the saved file, not only the object in memory."""
    path = work / "check.step"
    try:
        cq.exporters.export(cq.Workplane("XY").newObject([shape]), str(path), exportType="STEP")
        back = [s for v in cq.importers.importStep(str(path)).vals() for s in v.Solids()]
        volume = sum(s.Volume() for s in back)
    except Exception:  # noqa: BLE001
        raise CodeError("The saved STEP file could not be read back.") from None
    finally:
        path.unlink(missing_ok=True)
    if len(back) != stats["solids"] or abs(volume - stats["volume"]) > max(1e-3, 0.001 * stats["volume"]):
        raise CodeError("The saved STEP file does not match the model. Simplify fragile booleans and fillets.")
    stats["step_ok"] = True


def check_motion(shape, joints: list[dict], cq, steps: int = 24) -> list[dict]:
    """Move each jointed piece through its range, the others still, and refuse a collision at any sampled position."""
    solids = shape.Solids()
    report = []
    for joint in joints:
        index = joint["part"] - 1
        if index >= len(solids):
            raise CodeError(f"JOINTS names piece {joint['part']} but there are only {len(solids)}.")
        origin, axis, (start, end) = joint["origin"], joint["axis"], joint["range"]
        length = math.sqrt(sum(a * a for a in axis))
        for i in range(steps + 1):
            at = start + (end - start) * i / steps
            if joint["type"] == "revolute":
                moved = solids[index].rotate(cq.Vector(*origin), cq.Vector(*[o + a for o, a in zip(origin, axis)]), at)
            else:
                moved = solids[index].translate(cq.Vector(*[a / length * at for a in axis]))
            for k, other in enumerate(solids):
                if k != index and moved.intersect(other).Volume() > 1e-3:
                    unit = "degrees" if joint["type"] == "revolute" else "mm"
                    raise CodeError(f"Piece {joint['part']} hits piece {k + 1} at {at:g} {unit}. Add clearance or limit the range.")
        report.append({"part": joint["part"], "type": joint["type"], "range": [start, end], "positions": steps + 1})
    return report


def check_shape(shape, parts: int | None = None, names: list | None = None) -> dict:
    solids = shape.Solids()
    if not solids:
        raise CodeError("The result has no solids. Build a closed solid (extrude, revolve, loft or boolean), not just wires or faces.")
    if len(solids) > MAX_SOLIDS:
        raise CodeError(f"The result has {len(solids)} solids, more than {MAX_SOLIDS}. Merge or simplify.")
    faces = len(shape.Faces())
    if all(hasattr(s, "Faces") for s in solids) and faces > sum(len(s.Faces()) for s in solids):
        raise CodeError("The result has loose faces or open shells next to the solids. Return closed solids only.")
    if faces > MAX_FACES:
        raise CodeError(f"The result has {faces} faces, more than {MAX_FACES}. Simplify.")
    bb = shape.BoundingBox()
    diag = math.sqrt(bb.xlen ** 2 + bb.ylen ** 2 + bb.zlen ** 2)
    if diag > MAX_DIAGONAL_MM:
        raise CodeError(f"The model is {diag:.0f} mm across. Check the units: everything is in millimetres.")
    if diag < MIN_DIAGONAL_MM:
        raise CodeError(f"The model is only {diag:.4f} mm across. Check the units: everything is in millimetres.")
    volumes = [s.Volume() for s in solids]
    if not all(v > 0 for v in volumes):
        raise CodeError("A solid has no volume or is inside out. Check that profiles are closed and extruded, and that faces point outwards.")
    volume = sum(volumes)
    if not shape.isValid():
        raise CodeError("The solid fails the kernel's validity check, so it cannot be delivered. Look for self-intersecting profiles, "
                        "faces that only touch along an edge, or fillets and booleans on very thin features.")
    if parts is not None and len(solids) != parts:
        raise CodeError(f"The result has {len(solids)} separate solids but PARTS says {parts}. Union pieces that belong together "
                        "(overlap them slightly), or set PARTS to the number of separate pieces the request really needs.")
    stats = {"size": [round(bb.xlen, 4), round(bb.ylen, 4), round(bb.zlen, 4)], "min": [round(bb.xmin, 4), round(bb.ymin, 4), round(bb.zmin, 4)],
             "solids": len(solids), "faces": faces, "volume": round(volume, 4), "area": round(shape.Area(), 4), "valid": True}
    stats["overlaps_checked"] = check_overlaps(solids, names=names)
    if names:
        stats["part_names"] = list(names)
    stats["holes"] = round_holes(shape)
    stats["floating"] = floating_pieces(solids) if len(solids) > 1 else []
    stats["notes"] = []
    return stats


def part_meshes(shape, names: list, extent: float) -> list[dict]:
    """Each piece tessellated on its own, for the exploded view."""
    solids = shape.Solids()
    tol = max(0.02, extent * 0.0007)
    out = []
    for i, solid in enumerate(solids):
        verts, tris = solid.tessellate(tol, 0.3)
        name = names[i] if i < len(names) else f"part {i + 1}"
        out.append({"name": name, "v": [[round(p.x, 3), round(p.y, 3), round(p.z, 3)] for p in verts], "t": [list(t) for t in tris]})
    return out


def main() -> None:
    work = Path(sys.argv[1])
    job = json.loads((work / "job.json").read_text())
    exports = job.get("exports") or []
    mode = job.get("sandbox") or "strict"
    try:
        import cadquery as cq
        import nitoparts                                             # noqa: F401  now: the lock hides app files
    except Exception:                                                        # noqa: BLE001
        done(work, False, kind="infra", error="The CAD kernel is not available on this server.")
    # Lock down after the kernel is loaded and before any AI-written code runs. There is no way back from here.
    isolation = {"network": False, "files": False} if mode == "off" else codegen_sandbox.lock(work)
    missing = [k for k in {"strict": ("network", "files"), "network": ("network",)}.get(mode, ()) if not isolation[k]]
    if missing:
        done(work, False, kind="infra", error=f"This server cannot isolate the CAD code ({', '.join(missing)}), so it was not run.")
    try:
        lib = load_library(work, job.get("library") or {}, cq)
        names: list = []
        shape, values = run_build(job["source"], job.get("overrides") or {}, cq, lib, names)
        stats = check_shape(shape, CC.parse_parts(job["source"]), names)
        try:
            stats["explode"] = CC.parse_explode(job["source"])
        except ValueError as e:
            raise CodeError(str(e)) from None
        check_step(shape, stats, work, cq)
        joints = CC.parse_joints(job["source"])
        if joints:
            stats["joints"] = check_motion(shape, joints, cq)
        if len(shape.Solids()) > 1:
            stats["assembly"] = code_assembly.sequence(shape.Solids(), cq.Vector, [j["axis"] for j in joints])
            order = stats["assembly"].get("order")
            try:
                tools = CC.parse_tools(job["source"])
            except ValueError as e:
                raise CodeError(str(e)) from None
            if order:
                stats["tools"] = code_assembly.tool_access(shape.Solids(), order, tools, lambda r, h, o, a: cq.Solid.makeCylinder(
                    r, h, cq.Vector(*o), cq.Vector(*a)))
    except CodeError as e:
        done(work, False, kind="code", error=str(e)[:600])
    bb = shape.BoundingBox()
    diag = math.sqrt(bb.xlen ** 2 + bb.ylen ** 2 + bb.zlen ** 2)
    tol = min(0.5, max(0.01, diag * 0.0005))
    wp = cq.Workplane("XY").newObject([shape])
    try:
        cq.exporters.export(wp, str(work / "out.stl"), exportType="STL", tolerance=tol, angularTolerance=0.2)
        if "step" in exports:
            cq.exporters.export(wp, str(work / "out.step"), exportType="STEP")
        if "parts" in exports:
            extent = max(bb.xlen, bb.ylen, bb.zlen)
            (work / "out.parts").write_text(json.dumps(part_meshes(shape, stats.get("part_names") or [], extent)))
        if "brep" in exports:
            shape.exportBrep(str(work / "out.brep"))
    except Exception:                                                        # noqa: BLE001
        done(work, False, kind="code", error="The result could not be exported. The geometry may be invalid.")
    done(work, True, stats=stats, values=values, isolation=isolation)


if __name__ == "__main__":
    main()
