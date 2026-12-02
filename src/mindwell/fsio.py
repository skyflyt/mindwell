"""Atomic file writes.

``Path.write_text`` opens its target with mode ``"w"``, which truncates the
file before writing the new content. Anything that fails between those two
steps - an encoding error in the payload, a full disk, a killed process -
leaves the file at zero bytes, and the caller sees an exception that looks
recoverable while the data is already gone. This destroyed the same
production vault file twice in five days before this module existed; both
times a stray surrogate raised during the encode, after the truncate.

``atomic_write_text`` closes that window. It encodes first, so a bad payload
fails before anything touches disk. It writes to a sibling temporary file and
fsyncs it, then moves it over the target with ``os.replace``, which is atomic
on POSIX and NTFS. A reader observes the old content or the new content,
never an empty file.
"""

from __future__ import annotations

import os
import tempfile
from pathlib import Path


if os.name == "nt":
    import ctypes
    from ctypes import wintypes

    class _FileBasicInfo(ctypes.Structure):
        _fields_ = [(name, ctypes.c_int64) for name in
                    ("creation", "access", "write", "change")] + [("attributes", wintypes.DWORD)]

    _kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    _open_attributes = _kernel.CreateFileW
    _open_attributes.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD,
                                 ctypes.c_void_p, wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
    _open_attributes.restype = wintypes.HANDLE
    _basic = _kernel.GetFileInformationByHandleEx
    _basic.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
    _kernel.CloseHandle.argtypes = [wintypes.HANDLE]


def file_signature(path: Path) -> str | None:
    """Identify content edits including replacement and restored modification times."""
    info = path.stat()
    change = info.st_ctime_ns
    if os.name == "nt":
        # Python's Windows st_ctime can be the creation time. Request NT's
        # change time via a metadata-only handle shared with editors and sync.
        handle = _open_attributes(str(path), 0x80, 7, None, 3, 0, None)
        if handle == wintypes.HANDLE(-1).value:
            return None
        try:
            basic = _FileBasicInfo()
            if not _basic(handle, 0, ctypes.byref(basic), ctypes.sizeof(basic)):
                return None
            change = basic.change
        finally:
            _kernel.CloseHandle(handle)
    if not change or not info.st_ino:
        return None
    return f"{info.st_dev}:{info.st_ino}:{info.st_size}:{info.st_mtime_ns}:{change}"


def io_path(path: Path) -> Path:
    """Access long Windows filenames without changing the path shown to readers."""
    if os.name != "nt":
        return path
    name = os.path.abspath(path)
    if name.startswith("\\\\?\\") or len(name.encode("utf-16-le", "surrogatepass")) < 248 * 2:
        return path
    if name.startswith("\\\\"):
        return Path("\\\\?\\UNC\\" + name[2:])
    return Path("\\\\?\\" + name)


def atomic_write_text(path: Path, text: str, encoding: str = "utf-8") -> None:
    """Write ``text`` to ``path`` so the file is never observable half-written.

    The temporary file lives in ``path``'s own directory because
    ``os.replace`` is only atomic within one filesystem.
    """
    data = text.encode(encoding)
    atomic_write_bytes(path, data)


def atomic_write_bytes(path: Path, data: bytes) -> None:
    """Atomically replace binary content, including backup and restore files."""
    fd, tmp = tempfile.mkstemp(dir=str(path.parent),
                               prefix=f".{path.name}.", suffix=".tmp")
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise
