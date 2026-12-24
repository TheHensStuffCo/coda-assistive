# SPDX-License-Identifier: AGPL-3.0-only
# Copyright (C) 2026 Coda Assistive contributors
"""Local, encrypted, rolling journal ('recover the last hour').

Storage protection uses the OS keystore: Windows DPAPI (per-user) on Windows.
On other platforms a NullProtector is used in development only - never claim
encryption where none exists (see docs/DATA_MAP.md).
"""
from __future__ import annotations

import ctypes
import json
import os
import sys
import time
from pathlib import Path
from typing import Protocol


class Protector(Protocol):
    def protect(self, data: bytes) -> bytes: ...
    def unprotect(self, data: bytes) -> bytes: ...


class NullProtector:
    """Dev/test only: no encryption."""

    def protect(self, data: bytes) -> bytes:
        return data

    def unprotect(self, data: bytes) -> bytes:
        return data


class _DATA_BLOB(ctypes.Structure):
    _fields_ = [("cbData", ctypes.c_uint32), ("pbData", ctypes.POINTER(ctypes.c_char))]


class WindowsDPAPI:
    """Per-user DPAPI via crypt32 (no keys of our own)."""

    def __init__(self) -> None:
        if sys.platform != "win32":
            raise OSError("WindowsDPAPI is only available on Windows")
        self._crypt32 = ctypes.WinDLL("crypt32", use_last_error=True)
        self._kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        blob_p = ctypes.POINTER(_DATA_BLOB)
        self._crypt32.CryptProtectData.argtypes = [blob_p, ctypes.c_wchar_p, blob_p,
                                                   ctypes.c_void_p, ctypes.c_void_p,
                                                   ctypes.c_uint32, blob_p]
        self._crypt32.CryptProtectData.restype = ctypes.c_int
        self._crypt32.CryptUnprotectData.argtypes = [blob_p, ctypes.c_void_p, blob_p,
                                                     ctypes.c_void_p, ctypes.c_void_p,
                                                     ctypes.c_uint32, blob_p]
        self._crypt32.CryptUnprotectData.restype = ctypes.c_int
        self._kernel32.LocalFree.argtypes = [ctypes.c_void_p]
        self._kernel32.LocalFree.restype = ctypes.c_void_p

    @staticmethod
    def _make(data: bytes):
        buf = ctypes.create_string_buffer(data, len(data)) if data else ctypes.create_string_buffer(1)
        blob = _DATA_BLOB(len(data), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char)))
        return blob, buf

    def protect(self, data: bytes) -> bytes:
        blob_in, _keep = self._make(data)
        blob_out = _DATA_BLOB()
        ok = self._crypt32.CryptProtectData(ctypes.byref(blob_in), None, None, None, None, 0,
                                            ctypes.byref(blob_out))
        if not ok:
            raise ctypes.WinError(ctypes.get_last_error())
        try:
            return ctypes.string_at(blob_out.pbData, blob_out.cbData)
        finally:
            self._kernel32.LocalFree(blob_out.pbData)

    def unprotect(self, data: bytes) -> bytes:
        blob_in, _keep = self._make(data)
        blob_out = _DATA_BLOB()
        ok = self._crypt32.CryptUnprotectData(ctypes.byref(blob_in), None, None, None, None, 0,
                                              ctypes.byref(blob_out))
        if not ok:
            raise ctypes.WinError(ctypes.get_last_error())
        try:
            return ctypes.string_at(blob_out.pbData, blob_out.cbData)
        finally:
            self._kernel32.LocalFree(blob_out.pbData)


def default_protector() -> Protector:
    if sys.platform == "win32":
        return WindowsDPAPI()
    return NullProtector()


class Journal:
    """Rolling in-memory journal, persisted (protected) to a single file."""

    def __init__(self, path: Path | str | None = None, protector: Protector | None = None,
                 clock=time.time, max_age_hours: float = 1.0, max_entries: int = 500):
        self.path = Path(path) if path else None
        self.protector: Protector = protector or default_protector()
        self.clock = clock
        self.max_age = max_age_hours * 3600.0
        self.max_entries = max_entries
        self._entries: list[dict] = []
        if self.path is not None and self.path.exists():
            self.load()

    def append(self, kind: str, text: str, **extra) -> dict:
        entry = {"ts": self.clock(), "kind": kind, "text": text}
        entry.update(extra)
        self._entries.append(entry)
        self.prune()
        if self.path is not None:
            self.save()
        return entry

    def prune(self) -> None:
        cutoff = self.clock() - self.max_age
        self._entries = [e for e in self._entries if e.get("ts", 0) >= cutoff]
        if len(self._entries) > self.max_entries:
            self._entries = self._entries[-self.max_entries:]

    def entries(self, since_hours: float | None = None) -> list[dict]:
        if since_hours is None:
            return list(self._entries)
        cutoff = self.clock() - since_hours * 3600.0
        return [e for e in self._entries if e.get("ts", 0) >= cutoff]

    def save(self) -> None:
        assert self.path is not None
        raw = json.dumps({"entries": self._entries}).encode("utf-8")
        self.path.write_bytes(self.protector.protect(raw))

    def load(self) -> None:
        assert self.path is not None
        try:
            raw = self.protector.unprotect(self.path.read_bytes())
            data = json.loads(raw.decode("utf-8"))
            self._entries = list(data.get("entries", []))
        except Exception:
            # A journal that cannot be read must never crash the app or block dictation.
            self._entries = []
        self.prune()

    def wipe(self) -> None:
        self._entries = []
        if self.path is not None and self.path.exists():
            try:
                self.path.unlink()
            except OSError:
                pass
