"""Step 1: bad geometry is refused, and AI-written code runs cut off from the network, other processes and the server's files.
The geometry tests use fake solids. The isolation tests use the real Linux kernel. Neither needs CadQuery."""
from __future__ import annotations

import asyncio
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import codegen_check as CC
import codegen_llm as CL
import codegen_run as CR
import codegen_worker as CW


class Box:
    xlen = ylen = zlen = 10.0
    xmin = ymin = zmin = 0.0


class Solid:
    def __init__(self, volume=1000.0):
        self.v = volume

    def Volume(self):
        return self.v


class Shape:
    def __init__(self, *volumes, valid=True):
        self.solids, self.valid = [Solid(v) for v in volumes], valid

    def Solids(self):
        return self.solids

    def Faces(self):
        return [0] * 6

    def BoundingBox(self):
        return Box()

    def Area(self):
        return 600.0

    def isValid(self):
        return self.valid


def refused(shape, parts=None) -> str:
    try:
        CW.check_shape(shape, parts)
    except CW.CodeError as e:
        return str(e)
    raise AssertionError("bad geometry was accepted")


def test_bad_geometry_is_refused():
    assert "validity" in refused(Shape(1000.0, valid=False))
    assert "inside out" in refused(Shape(1000.0, -5.0))
    assert "no solids" in refused(Shape())
    assert "PARTS says 1" in refused(Shape(1.0, 1.0), 1)
    assert CW.check_shape(Shape(1000.0), 1)["valid"]
    assert CW.check_shape(Shape(1.0, 1.0), 2)["solids"] == 2
    assert CW.check_shape(Shape(1.0, 1.0))["solids"] == 2          # models saved before PARTS existed still rebuild


HEAD = 'import cadquery as cq\nPARAMS = {"a": {"default": 1, "min": 0, "max": 2}}\n'
CODE = HEAD + "def build(p):\n    return cq.Workplane()\n"


def test_parts_declaration_is_checked():
    assert CC.parse_parts(CODE) is None and CC.parse_parts("PARTS = 3\n" + CODE) == 3
    for bad in ("PARTS = 0", "PARTS = 2.5", "PARTS = 1 + 1", "PARTS = True"):
        assert CC.validate(HEAD + bad + "\ndef build(p):\n    return 1\n"), bad


def test_the_repair_loop_sends_loose_pieces_back():
    replies = [json.dumps({"summary": "s", "code": CODE}), json.dumps({"summary": "s", "code": CODE})]
    counts = [3, 1]

    async def runner(code, overrides, exports, library=None):
        return {"ok": True, "stl": b"x", "stats": {"solids": counts.pop(0)}, "values": {}}

    out = asyncio.run(CL.generate("a bracket", lambda m: replies.pop(0), runner))
    assert out["ok"] and out["attempts"] == 2


def test_production_cannot_switch_the_sandbox_off():
    old = dict(os.environ)
    try:
        os.environ.update(ENVIRONMENT="production", CODEGEN_SANDBOX="off")
        assert CR.sandbox_mode() == "strict"
        os.environ.pop("CODEGEN_SANDBOX")
        assert CR.sandbox_mode() == "strict"
    finally:
        os.environ.clear()
        os.environ.update(old)


PROBE = r'''
import json, os, socket, subprocess, sys, threading, signal
from pathlib import Path
sys.path.insert(0, ROOT)
import codegen_sandbox
work = Path(WORK)
state = codegen_sandbox.lock(work)

def blocked(fn):
    try:
        fn()
    except (PermissionError, OSError, RuntimeError):
        return True
    return False

def thread():
    t = threading.Thread(target=lambda: None); t.start(); t.join()

print(json.dumps({"state": state,
    "tcp": blocked(lambda: socket.socket()),
    "udp": blocked(lambda: socket.socket(socket.AF_INET, socket.SOCK_DGRAM)),
    "exec": blocked(lambda: subprocess.run(["/bin/true"])),
    "fork": blocked(os.fork),
    "kill_parent": blocked(lambda: os.kill(os.getppid(), 0)),
    "read_secret": blocked(lambda: open(SECRET).read()),
    "read_app": blocked(lambda: open(ROOT + "/config.py").read()),
    "read_parent_env": blocked(lambda: open(f"/proc/{os.getppid()}/environ", "rb").read()),
    "write_outside": blocked(lambda: open(SECRET, "w").write("x")),
    "work_ok": not blocked(lambda: (work / "out.txt").write_text("ok")),
    "threads_ok": not blocked(thread),
    "import_ok": not blocked(lambda: __import__("decimal"))}))
'''


def probe() -> dict:
    with tempfile.TemporaryDirectory() as work, tempfile.TemporaryDirectory() as other:
        secret = Path(other) / ".env"
        secret.write_text("KEY=1")
        src = f"ROOT={str(ROOT)!r}\nWORK={work!r}\nSECRET={str(secret)!r}\n" + PROBE
        run = subprocess.run([sys.executable, "-c", src], capture_output=True, text=True, timeout=30)
        assert run.returncode == 0, run.stderr
        assert secret.read_text() == "KEY=1"
        return json.loads(run.stdout)


def test_the_real_kernel_cuts_the_worker_off():
    if not sys.platform.startswith("linux"):
        return
    r = probe()
    state = r.pop("state")
    print("isolation on this host:", state)
    assert state["network"], state
    assert r["tcp"] and r["udp"] and r["exec"] and r["fork"] and r["kill_parent"], r
    assert r["work_ok"] and r["threads_ok"] and r["import_ok"], r
    if state["files"]:
        assert r["read_secret"] and r["read_app"] and r["read_parent_env"] and r["write_outside"], r
