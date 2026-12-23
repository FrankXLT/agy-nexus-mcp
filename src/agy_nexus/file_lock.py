# SPDX-License-Identifier: AGPL-3.0-or-later
"""Cross-platform advisory file locking and permission helpers."""
from __future__ import annotations

import contextlib
import ctypes
import errno
import os
import sys
import time
from pathlib import Path
from typing import Any

try:
    import fcntl as _fcntl
except ImportError:
    _fcntl = None
_msvcrt = None
if _fcntl is None or sys.platform == "win32":
    with contextlib.suppress(ImportError):
        import msvcrt as _msvcrt

LOCK_SH: int = _fcntl.LOCK_SH if _fcntl is not None else 1
LOCK_EX: int = _fcntl.LOCK_EX if _fcntl is not None else 2
LOCK_NB: int = _fcntl.LOCK_NB if _fcntl is not None else 4
LOCK_UN: int = _fcntl.LOCK_UN if _fcntl is not None else 8
_CONTENTION = (errno.EACCES, errno.EAGAIN, errno.EDEADLK)
_LOCKFILE_FAIL_IMMEDIATELY, _LOCKFILE_EXCLUSIVE_LOCK, _ERROR_LOCK_VIOLATION = 0x1, 0x2, 33

class _Overlapped(ctypes.Structure):
    """Minimal Win32 OVERLAPPED structure for byte-range locking at offset 0."""
    _fields_ = [("Internal", ctypes.c_size_t), ("InternalHigh", ctypes.c_size_t), ("Offset", ctypes.c_uint32), ("OffsetHigh", ctypes.c_uint32), ("hEvent", ctypes.c_void_p)]

def _fileno(fd_or_fh: int | Any) -> int:
    return fd_or_fh if isinstance(fd_or_fh, int) else fd_or_fh.fileno()

def is_posix_lock() -> bool:
    """Return True when POSIX fcntl locking is active."""
    return _fcntl is not None

def _win32_error(err: int) -> OSError:
    win_err = getattr(ctypes, "WinError", None)
    return win_err(err) if win_err is not None else OSError(errno.EIO, f"Win32 error {err}")

def _win32_lock(fd: int, flags: int, timeout_s: float) -> None:
    """Acquire or release a Windows file lock via kernel32 LockFileEx/UnlockFileEx."""
    k32, u32 = ctypes.WinDLL("kernel32", use_last_error=True), ctypes.c_uint32
    handle = ctypes.c_void_p(_msvcrt.get_osfhandle(fd))
    if flags & LOCK_UN:
        ov = _Overlapped()
        if not k32.UnlockFileEx(handle, u32(0), u32(1), u32(0), ctypes.byref(ov)):
            raise _win32_error(ctypes.get_last_error())
        return
    dw_flags = (_LOCKFILE_EXCLUSIVE_LOCK if (flags & LOCK_EX) else 0) | (_LOCKFILE_FAIL_IMMEDIATELY if (flags & LOCK_NB) else 0)
    deadline = 0.0 if (flags & LOCK_NB) else time.monotonic() + max(0.05, timeout_s)
    while True:
        ov = _Overlapped()
        if k32.LockFileEx(handle, u32(dw_flags), u32(0), u32(1), u32(0), ctypes.byref(ov)):
            return
        err = ctypes.get_last_error()
        if err != _ERROR_LOCK_VIOLATION:
            raise _win32_error(err)
        if flags & LOCK_NB:
            raise BlockingIOError(errno.EAGAIN, f"Resource temporarily unavailable (winerror {err})")
        if time.monotonic() >= deadline:
            raise TimeoutError(f"Timed out acquiring lock on fd {fd}")
        time.sleep(0.02)

def _msvcrt_lock(fd: int, flags: int, timeout_s: float) -> None:
    """Fallback advisory lock using msvcrt.locking at offset 0."""
    saved_pos: int | None = None
    with contextlib.suppress(OSError):
        saved_pos = os.lseek(fd, 0, os.SEEK_CUR)
    os.lseek(fd, 0, os.SEEK_SET)
    try:
        if flags & LOCK_UN:
            _msvcrt.locking(fd, _msvcrt.LK_UNLCK, 1)
            return
        mode = _msvcrt.LK_NBRLCK if (flags & LOCK_SH) and not (flags & LOCK_EX) else _msvcrt.LK_NBLCK
        deadline = 0.0 if (flags & LOCK_NB) else time.monotonic() + max(0.05, timeout_s)
        while True:
            try:
                _msvcrt.locking(fd, mode, 1)
                return
            except OSError as exc:
                if exc.errno not in _CONTENTION:
                    raise
                if flags & LOCK_NB:
                    raise BlockingIOError(errno.EAGAIN, str(exc)) from exc
                if time.monotonic() >= deadline:
                    raise TimeoutError(f"Timed out acquiring lock on fd {fd}") from exc
                time.sleep(0.02)
    finally:
        if saved_pos is not None:
            with contextlib.suppress(OSError):
                os.lseek(fd, saved_pos, os.SEEK_SET)

def flock(fd_or_fh: int | Any, flags: int, *, timeout_s: float = 30.0) -> None:
    """Acquire or release an advisory lock on fd_or_fh."""
    if not (flags & (LOCK_SH | LOCK_EX | LOCK_UN)):
        raise OSError(errno.EINVAL, "Invalid lock flags")
    if _fcntl is not None:
        _fcntl.flock(_fileno(fd_or_fh), flags)
        return
    if _msvcrt is None:
        raise OSError(errno.ENOTSUP, "No file locking backend available")
    fd = _fileno(fd_or_fh)
    if sys.platform == "win32" and hasattr(_msvcrt, "get_osfhandle"):
        _win32_lock(fd, flags, timeout_s)
        return
    _msvcrt_lock(fd, flags, timeout_s)
def funlock(fd_or_fh: int | Any) -> None:
    """Release an advisory lock on fd_or_fh."""
    flock(fd_or_fh, LOCK_UN)

def safe_fchmod(fd: int, mode: int = 0o600) -> None:
    """Apply fchmod(fd, mode) when supported by the OS."""
    fchmod = getattr(os, "fchmod", None)
    if fchmod is not None:
        fchmod(fd, mode)

def safe_fchmod_600(fd: int) -> None:
    """Apply 0o600 permissions to an open file descriptor when supported."""
    safe_fchmod(fd, 0o600)

def safe_chmod_600(path: Path | str) -> None:
    """Apply 0o600 permissions to path, ignoring OSError when non-POSIX."""
    try:
        os.chmod(path, 0o600)
    except OSError:
        if _fcntl is not None:
            raise
