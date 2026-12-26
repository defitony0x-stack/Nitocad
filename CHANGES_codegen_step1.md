# Code engine, step 1: refuse bad geometry, isolate the code

## Geometry gate (codegen_worker.py, codegen_llm.py)
- A solid that fails the kernel's validity check is refused (it used to be delivered with a note). So are empty or inside-out solids.
- New code must deliver one solid unless it declares `PARTS = n`. A mismatch goes back to the AI to repair.
- Slider rebuilds apply the same checks. A saved model that was already invalid will now be refused on rebuild or export.

## Isolation (codegen_sandbox.py, codegen_run.py)
- seccomp: no sockets, new programs or processes, and no signalling or reading other processes.
- Landlock: reads limited to Python and system libraries, writes limited to the work folder.
- `CODEGEN_SANDBOX`: `strict` (both required), `network` (file lock optional), `off` (ignored in production).
  Unset means `strict` when `ENVIRONMENT=production`. A host that cannot enforce it returns 503 and credits are refunded.
- The server marks itself non-dumpable, so debuggers such as py-spy need root to attach.

## Before deploying
1. On a machine with CadQuery: `pytest tests/test_codegen*.py`. The kernel tests have not been run yet.
2. On the target host: `python -m pytest -s tests/test_codegen_gate.py` and check it prints both network and files as True.
   Some container platforms (gVisor based) have no Landlock. There, use `CODEGEN_SANDBOX=network` only if the files are otherwise protected.

Not covered: file_import.py and the other subprocesses are unchanged.
