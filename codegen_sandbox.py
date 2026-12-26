"""OS-level lockdown of the codegen worker, applied by the worker itself just before AI-written code runs.

Two Linux mechanisms, both usable without root or extra packages:
  * seccomp: no sockets, no new programs or processes, no signalling or reading other processes
  * Landlock: files can only be read from the Python / system library folders, and written only in the work folder

lock(work) returns {"network": bool, "files": bool}: what is really in force. It never claims more than the kernel
accepted. The caller decides whether a missing layer is fatal (see CODEGEN_SANDBOX in codegen_run.py).
"""
from __future__ import annotations

import ctypes
import os
import platform
import sys
from pathlib import Path

_ARCH = {
    "x86_64": {"audit": 0xC000003E, "seccomp": 317, "clone": 56, "tgkill": 234,
               "deny": (41, 42, 44, 46, 307, 49, 50, 53, 57, 58, 59, 322, 101, 310, 311, 62, 200, 129, 424, 425)},
    "aarch64": {"audit": 0xC00000B7, "seccomp": 277, "clone": 220, "tgkill": 131,
                "deny": (198, 203, 206, 211, 269, 200, 201, 199, 221, 281, 117, 270, 271, 129, 130, 138, 424, 425)},
}
_CLONE3 = 435
_CLONE_THREAD = 0x00010000
_LANDLOCK_CREATE, _LANDLOCK_ADD, _LANDLOCK_RESTRICT = 444, 445, 446
_PR_SET_NO_NEW_PRIVS = 38

# BPF opcodes
_LD, _JEQ, _JGE, _JSET, _RET = 0x20, 0x15, 0x35, 0x45, 0x06
_ALLOW, _KILL, _ERRNO = 0x7FFF0000, 0x80000000, 0x00050000


class _Filter(ctypes.Structure):
    _fields_ = [("code", ctypes.c_ushort), ("jt", ctypes.c_ubyte), ("jf", ctypes.c_ubyte), ("k", ctypes.c_uint32)]


class _Prog(ctypes.Structure):
    _fields_ = [("len", ctypes.c_ushort), ("filter", ctypes.POINTER(_Filter))]


class _RulesetAttr(ctypes.Structure):
    _fields_ = [("handled_access_fs", ctypes.c_uint64)]


class _PathAttr(ctypes.Structure):
    _pack_ = 1
    _fields_ = [("allowed_access", ctypes.c_uint64), ("parent_fd", ctypes.c_int32)]


def _libc():
    libc = ctypes.CDLL(None, use_errno=True)
    libc.syscall.restype = ctypes.c_long
    return libc


def _program(arch: dict, pid: int) -> list[tuple[int, int, int, int]]:
    eperm, enosys = _ERRNO | 1, _ERRNO | 38
    p = [(_LD, 0, 0, 4), (_JEQ, 1, 0, arch["audit"]), (_RET, 0, 0, _KILL),
         (_LD, 0, 0, 0)]
    if arch["audit"] == 0xC000003E:                    # refuse the x32 syscall numbers, which would slip past the list
        p += [(_JGE, 0, 1, 0x40000000), (_RET, 0, 0, eperm)]
    for nr in arch["deny"]:
        p += [(_JEQ, 0, 1, nr), (_RET, 0, 0, eperm)]
    # clone3 hides its flags in memory, so report "not there": libc then uses clone, which can be checked
    p += [(_JEQ, 0, 1, _CLONE3), (_RET, 0, 0, enosys)]
    # clone: threads only
    p += [(_JEQ, 0, 4, arch["clone"]), (_LD, 0, 0, 16), (_JSET, 1, 0, _CLONE_THREAD), (_RET, 0, 0, eperm), (_RET, 0, 0, _ALLOW)]
    # tgkill: only our own threads
    p += [(_JEQ, 0, 4, arch["tgkill"]), (_LD, 0, 0, 16), (_JEQ, 1, 0, pid), (_RET, 0, 0, eperm), (_RET, 0, 0, _ALLOW)]
    p += [(_RET, 0, 0, _ALLOW)]
    return p


def _block_syscalls(libc) -> bool:
    arch = _ARCH.get(platform.machine())
    if arch is None:
        return False
    rows = _program(arch, os.getpid())
    filters = (_Filter * len(rows))(*[_Filter(*r) for r in rows])
    prog = _Prog(len(rows), filters)
    # SECCOMP_SET_MODE_FILTER with TSYNC: applies to every thread, including ones the CAD kernel already started
    return libc.syscall(ctypes.c_long(arch["seccomp"]), ctypes.c_long(1), ctypes.c_long(1), ctypes.byref(prog)) == 0


def readable_roots() -> list[str]:
    """Folders the worker may read: the interpreter and system libraries. Never a folder that holds the application
    itself (its .env and database live there or beside it)."""
    app = Path(__file__).resolve().parent
    wanted = [sys.prefix, sys.base_prefix, sys.exec_prefix, "/usr", "/lib", "/lib64", "/etc/ld.so.cache", "/etc/fonts",
              "/proc/self", "/proc/cpuinfo", "/proc/meminfo", "/sys/devices/system/cpu", "/dev/urandom", os.environ.get("CONDA_PREFIX", "")]
    wanted += os.environ.get("LD_LIBRARY_PATH", "").split(":")
    wanted += [p for p in sys.path if p and ("site-packages" in p or "dist-packages" in p)]
    out = []
    for w in wanted:
        if not w or not os.path.exists(w):
            continue
        real = Path(w).resolve()
        if real == app or real in app.parents and str(real) not in ("/usr",):
            continue
        out.append(w)
    return out


def _restrict_files(libc, work: Path) -> bool:
    abi = libc.syscall(ctypes.c_long(_LANDLOCK_CREATE), None, ctypes.c_long(0), ctypes.c_long(1))
    if abi < 1:
        return False
    handled = (1 << 13) - 1
    if abi >= 2:
        handled |= 1 << 13
    if abi >= 3:
        handled |= 1 << 14
    attr = _RulesetAttr(handled)
    ruleset = libc.syscall(ctypes.c_long(_LANDLOCK_CREATE), ctypes.byref(attr), ctypes.c_long(ctypes.sizeof(attr)), ctypes.c_long(0))
    if ruleset < 0:
        return False
    file_rights = 1 | 2 | 4 | (1 << 14)
    read_only = 1 | 4 | 8

    def allow(path: str, rights: int) -> None:
        fd = os.open(path, os.O_PATH | os.O_CLOEXEC)
        try:
            if not os.path.isdir(path):
                rights &= file_rights
            rule = _PathAttr(rights & handled, fd)
            if libc.syscall(ctypes.c_long(_LANDLOCK_ADD), ctypes.c_long(ruleset), ctypes.c_long(1), ctypes.byref(rule), ctypes.c_long(0)):
                raise OSError(ctypes.get_errno(), "landlock rule refused")
        finally:
            os.close(fd)

    try:
        for root in readable_roots():
            allow(root, read_only)
        allow("/dev/null", 2 | 4)
        allow(str(work), handled & ~1)
        return libc.syscall(ctypes.c_long(_LANDLOCK_RESTRICT), ctypes.c_long(ruleset), ctypes.c_long(0)) == 0
    except OSError:
        return False
    finally:
        os.close(ruleset)


def lock(work: Path) -> dict[str, bool]:
    state = {"network": False, "files": False}
    if not sys.platform.startswith("linux"):
        return state
    libc = _libc()
    if libc.prctl(_PR_SET_NO_NEW_PRIVS, 1, 0, 0, 0):
        return state
    state["files"] = _restrict_files(libc, work)          # first: Landlock needs syscalls the filter leaves alone
    state["network"] = _block_syscalls(libc)
    return state
