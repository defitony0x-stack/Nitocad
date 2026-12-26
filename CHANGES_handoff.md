# Code-to-CAD handoff changes
- Visual review is advisory: a part that passed hard checks is kept if later repairs fail.
- Hard gate: rejects loose faces/open shells; re-imports the saved STEP and compares solids and volume.
- Staged build (code_stages.py): requests of 200+ characters may be split into up to 4 stages. A failed stage fails the build, no charge.
- Design intent: holes, size, base datum, interfaces, load; saved and updated on revision.
- Load check: optional max displacement limit.
- Evidence (code_evidence.py): PASS/FAIL/UNKNOWN/STALE list in the API reply, "Not verified" line in the summary.
- Assembly: reports floating pieces, and tests a straight-line disassembly order (code_assembly.py). Tool and hand access are not checked.
- Prompt: edit the source, state assumptions, never claim testing.
Cost: staged builds and intent updates use extra model calls under the same credit charge.
Not run: pytest suite, real CadQuery kernel, real models.
- Also: two-move and twist-then-pull paths, declared tool clearance (TOOLS). Hands, snap fits and threads are still UNKNOWN.
- Studio shows the check list. scripts/verify_assembly.py tests the assembly checks on a real kernel (not yet run).
