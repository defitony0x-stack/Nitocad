"""The code engine behind generate_from_text: /generate, the MCP servers and automation all come through here.
Returns the same result shape as the template path, and records an ordinary job so downloads and exports work."""
from __future__ import annotations

import asyncio
import json
import logging
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import codegen_llm
import codegen_run
import db
import storage
from config import get_settings

log = logging.getLogger(__name__)
NATIVE = ("stl", "step", "brep")


def _run(coro: Any) -> Any:
    """Run a coroutine from synchronous code, whether or not this thread already has a running loop."""
    with ThreadPoolExecutor(1) as pool:
        return pool.submit(asyncio.run, coro).result()


def _make_llm(api_key: str | None, model: str | None):
    import ai_models
    settings = get_settings()
    key = api_key or settings.DEEPSEEK_API_KEY
    if not key:
        return None
    return ai_models._openai_compatible(key, settings.DEEPSEEK_BASE_URL, model or settings.CHAT_PLANNER_MODEL
                                        or settings.DEEPSEEK_DEFAULT_MODEL,
                                        float(ai_models.for_code(settings).DEEPSEEK_TIMEOUT_SECONDS), temperature=0.1)


def _failed(message: str, job_id: str | None = None) -> dict[str, Any]:
    return {"success": False, "job_id": job_id, "error": message, "error_type": "code_engine"}


def generate(generator: Any, description: str, user_id: str, *, api_key: str | None = None, model: str | None = None,
             llm: Any = None) -> dict[str, Any]:
    """No template fallback: when the code cannot be built, the person is told so (and the caller refunds)."""
    llm = llm or _make_llm(api_key, model)
    if llm is None:
        return _failed("The AI that writes the CAD code is not configured on this server.")
    import code_review
    try:
        out = _run(codegen_llm.generate(description, llm, codegen_run.run, exports=("step",), measure=True,
                                        vision=code_review.vision_llm(get_settings())))
    except Exception:  # noqa: BLE001  busy or no kernel: an outage, reported as one
        log.exception("code engine could not run")
        return _failed("The CAD builder is busy or unavailable. Try again in a moment.")
    if not out["ok"]:
        return _failed("Could not build that: " + " | ".join(out.get("errors") or [])[:600])

    result = out["result"]
    values = result.get("values") or {}
    stem = f"codegen_{uuid.uuid4().hex}"
    paths: dict[str, Path] = {}
    for fmt in ("stl", "step"):
        if result.get(fmt):
            paths[fmt] = Path(generator.output_dir) / f"{stem}.{fmt}"
            paths[fmt].write_bytes(result[fmt])
    urls = {f: storage.upload_export(str(p), f) or f"/download/{f}/{p.name}" for f, p in paths.items()}
    stats = result.get("stats") or {}
    job_id = db.record_job(description=description, user_id=user_id, success=True, part_type="codegen",
                           parameters={"code": out["code"], "values": values, "stats": stats}, used_deepseek=True,
                           step_url=urls.get("step"), stl_url=urls.get("stl"), parser="codegen", state="settled",
                           verification_report={"passed": True, "measured": stats, "checked": out.get("checked")})
    response = {"success": True, "job_id": job_id, "error": None, "verification": {"measured": stats, "checked": out.get("checked")},
                "parameters": {"part_type": "codegen", "parameters": values},
                "validation": {"warnings": out.get("warnings") or [], "errors": [], "corrections": [], "flags": []},
                "provenance": {"parser": "codegen", "retry_count": out["attempts"] - 1}}
    for fmt in ("stl", "step"):
        response[f"{fmt}_file"] = str(paths[fmt]) if fmt in paths else None
        response[f"{fmt}_url"] = urls.get(fmt)
    return response


def export(generator: Any, job: dict, fmt: str, out_path: Path) -> Path:
    """One format of a code job. The stored code is re-run in the sandbox; formats the sandbox does not write are made
    here from its STEP file, which is data, not code."""
    import exporters
    from errors import GenerationError

    stored = json.loads(job["parameters"])
    native = fmt if fmt in NATIVE else "step"
    library: dict = {}
    import codegen_check
    wanted = codegen_check.parse_library(stored["code"])
    if wanted:
        import codegen_parts
        resolved = _run(codegen_parts.PartResolver().resolve(wanted))
        if not resolved.get("ok"):
            raise GenerationError(str(resolved.get("error")))
        library = resolved["parts"]
    result = _run(codegen_run.run(stored["code"], stored.get("values") or {}, () if native == "stl" else (native,), library))
    if not result.get("ok") or not result.get(native):
        raise GenerationError(result.get("error") or f"{fmt.upper()} export failed")
    if native == fmt:
        out_path.write_bytes(result[fmt])
        return out_path
    import cadquery as cq
    step = out_path.with_suffix(".src.step")
    step.write_bytes(result["step"])
    try:
        exporters.export_all(cq.importers.importStep(str(step)), generator.output_dir, out_path.stem, formats=[fmt],
                             part_name="codegen", material=job.get("material"), part_type="codegen")
    finally:
        step.unlink(missing_ok=True)
    return out_path
