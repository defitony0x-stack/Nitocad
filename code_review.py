"""A second look: render the built mesh from four sides and ask a vision model what is visibly wrong. Advisory only:
it can send the code back once, it can never approve a part."""
from __future__ import annotations

import base64
import io
import json
import math
from typing import Any, Callable


def render(stl: bytes, size: int = 420) -> bytes:
    """PNG with front, side, top and isometric views, flat shaded, drawn back to front."""
    import numpy as np
    from PIL import Image, ImageDraw

    import mesh_formats

    verts, tris = mesh_formats.read_stl(stl)
    v = np.asarray(verts, dtype=float)
    t = np.asarray(tris, dtype=int)[:60000]
    v = v - (v.max(0) + v.min(0)) / 2
    scale = 0.42 * size / max(float(np.linalg.norm(v, axis=1).max()), 1e-9)
    s, c = math.sqrt(0.5), math.sqrt(1 / 3)
    views = [("front", ((1, 0, 0), (0, 0, 1), (0, -1, 0))), ("side", ((0, 1, 0), (0, 0, 1), (1, 0, 0))),
             ("top", ((1, 0, 0), (0, 1, 0), (0, 0, 1))),
             ("iso", ((s, s, 0), (-s * c, s * c, math.sqrt(2 / 3)), (c, -c, c)))]
    sheet = Image.new("RGB", (size * 2, size * 2), "white")
    for i, (name, axes) in enumerate(views):
        p = v @ np.array(axes, dtype=float).T
        faces = p[t]
        normals = np.cross(faces[:, 1] - faces[:, 0], faces[:, 2] - faces[:, 0])
        normals /= np.maximum(np.linalg.norm(normals, axis=1, keepdims=True), 1e-12)
        tile = Image.new("RGB", (size, size), "white")
        draw = ImageDraw.Draw(tile)
        for k in np.argsort(faces[:, :, 2].mean(1)):
            shade = int(70 + 160 * abs(float(normals[k, 2])))
            pts = [(size / 2 + x * scale, size / 2 - y * scale) for x, y, _ in faces[k]]
            draw.polygon(pts, fill=(shade, shade, min(255, shade + 20)))
        draw.text((8, 8), name, fill="black")
        sheet.paste(tile, ((i % 2) * size, (i // 2) * size))
    out = io.BytesIO()
    sheet.save(out, "PNG")
    return out.getvalue()


class NotReviewed(list):
    """Empty like a clean review, but says the review never happened."""


def review(vision_llm: Callable, prompt: str, stl: bytes) -> list[str]:
    try:
        image = "data:image/png;base64," + base64.b64encode(render(stl)).decode()
        text = vision_llm([{"role": "user", "content": [
            {"type": "text", "text": "These are four views of a CAD model built for this request:\n" + prompt +
             "\nList only clear, visible faults: a missing feature, a floating or misplaced piece, a wrong overall shape. "
             'Reply as JSON: {"faults": []}. An empty list when nothing is clearly wrong.'},
            {"type": "image_url", "image_url": {"url": image}}]}])
        faults = json.loads(text[text.index("{"): text.rindex("}") + 1]).get("faults") or []
        return [str(f)[:200] for f in faults][:4]
    except Exception:  # noqa: BLE001  the review is extra: it never blocks a build. NotReviewed says so
        return NotReviewed()


def vision_llm(settings: Any) -> Callable | None:
    """A model that can see (DeepSeek here cannot). None when no OpenAI key is set, and then nothing is reviewed."""
    import ai_models
    if not getattr(settings, "OPENAI_API_KEY", None):
        return None
    return ai_models._openai_compatible(settings.OPENAI_API_KEY, settings.OPENAI_BASE_URL, settings.OPENAI_MODEL,
                                        float(settings.AI_TIMEOUT_SECONDS), temperature=None)
