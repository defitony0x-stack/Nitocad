# Precision and scale

## Fixed
1. Overall size: 0.01 mm, or 0.001% on very large parts (was 0.5 mm or 0.5%).
2. Named axes are checked (length X, width Y, height Z), so a swap fails. Sizes with no named axis are still compared sorted.
3. Holes: bolt circle, spacing, edge distance and coordinates are measured when the request states them.
4. Overlap and floating checks cover every piece. If time runs out, the result is UNKNOWN.
5. Claude code replies: 8000 tokens (was 1200).
6. Code writing timeout: 120 s in codegen_api.py and code_engine.py (was 20 or 30 s).
7. Up to 4 linear static load cases. Fatigue, buckling, vibration and thermal show as UNKNOWN.

## Added
- requirement_sheet.py: "requirements" in the /codegen reply.
- system_tree.py and POST /codegen/system/check, body {"tree": ...}.
- sizing.py: beam, torsion, buckling, frequency, fatigue, thermal and ISO 286 fit formulas. Not called by the builder yet.
- examples/: bearing housing, wing panel, wing system tree.

## Not done
- No FEA for fatigue, buckling, vibration or heat.
- Wall thickness is not measured.
- The system tree has no screen in Studio and is not saved on the server.
- The wing is a geometry skeleton. It has no aerodynamic or structural design.

## Verify
Push to a branch and read the GitHub Actions run. It installs CadQuery and runs the full suite.

## Flow, explode and cars (second pass)
- Explode: code models return named pieces and Studio explodes those, not triangle islands.
- Pieces may not overlap, and every clash is reported at once. Up to 5 attempts for big builds, 120 s kernel limit, 400-line files.
- Cars with engines: open engine bay, separate bonnet and engine pieces. Named cars get their approximate real size.
- Chat: thanks, help and "explode it" no longer rewrite or charge. "Build me a car" starts a new model.
- A stated limit no longer sends a new design to templates. Drawing and blueprint requests use the building pipeline.
- Prompts: up to 10,000 characters (chat, code builder, web API and Studio inputs).

## Billing (third pass)
- AI-written builds from /generate and automation now cost the same as in chat (Basic 10, Plus 25, Advanced 40).
- Each build or edit can call the AI at most 8 times.
- The first 3 edits of each code-built model are free.
- With NITOCAD_PROVIDER_RATES set, very large builds cost more, up to 4 times the flat price. Without it, prices stay flat.
- Bachs refund.paid and dispute.lost remove the matching unspent pack credits. Plan refunds are logged for manual review.
- BOT Chain payments removed. BOT Chain wallet sign-in and design anchoring remain.
