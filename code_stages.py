"""Staged building for complex requests: each stage edits the last verified code, so a failed stage is rolled back."""
from __future__ import annotations

import asyncio
import json

MAX_STAGES = 4
PROMPT = """Split a CAD request into 2 to 4 build stages in order (main body first, then features, then details).
Reply as JSON: {"stages": ["..."]}. Each stage is one instruction that keeps every stated dimension.
Reply {"stages": []} when the part is simple enough to write in one pass."""


def plan(llm, prompt: str) -> list[str]:
    if len(prompt) < 200:                    # short requests are not worth a planning call
        return []
    try:
        text = llm([{"role": "system", "content": PROMPT}, {"role": "user", "content": prompt}])
        stages = json.loads(text[text.index("{"): text.rindex("}") + 1])["stages"]
        stages = [str(s)[:500] for s in stages][:MAX_STAGES]
        return stages if len(stages) > 1 else []
    except Exception:  # noqa: BLE001  no plan means one pass
        return []


async def build(prompt: str, llm, runner, generate, **kw) -> dict:
    stages = await asyncio.to_thread(plan, llm, prompt)
    if not stages or kw.get("previous_code"):
        return await generate(prompt, llm, runner, **kw)
    import code_spec
    spec = await asyncio.to_thread(code_spec.extract, llm, prompt) if kw.get("measure") else {}
    code, attempts, out = None, 0, {}
    for i, stage in enumerate(stages, 1):
        last = i == len(stages)
        ask = f"Full request (for context): {prompt}\nBuild only up to stage {i} of {len(stages)}: {stage}"
        out = await generate(ask, llm, runner, **{**kw, "previous_code": code, "spec": spec if last else {},
                                                  "vision": kw.get("vision") if last else None})
        attempts += out.get("attempts", 0)
        if not out.get("ok"):
            return {**out, "attempts": attempts,
                    "errors": [f"Stage {i} of {len(stages)} failed ({stage[:80]})."] + out.get("errors", [])[-2:]}
        code = out["code"]
    return {**out, "attempts": attempts, "stages": stages}
