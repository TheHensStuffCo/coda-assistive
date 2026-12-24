# SPDX-License-Identifier: AGPL-3.0-only
# Copyright (C) 2026 Coda Assistive contributors
"""The physical switch: one button, any key. No global keyboard hooks.

`HotkeySwitch` registers ONE system hotkey with Win32 `RegisterHotKey` in a
background message loop. There is no `SetWindowsHookEx`, no raw key logging -
Windows only tells us when that single hotkey fires. The switch toggles: press
to open the mic, press again to close it.
"""
from __future__ import annotations

import ctypes
import os
import sys
import tempfile
import threading
import time
from typing import Callable

MOD_ALT = 0x0001
MOD_CONTROL = 0x0002
MOD_SHIFT = 0x0004
MOD_WIN = 0x0008
WM_QUIT = 0x0012
WM_HOTKEY = 0x0312
VK_F12 = 0x7B
DEFAULT_MODIFIERS = MOD_CONTROL | MOD_ALT | MOD_SHIFT


class SwitchController:
    """Toggle semantics, pure logic (tested without Windows)."""

    def __init__(self, on_start: Callable[[], None], on_stop: Callable[[], None]):
        self.on_start = on_start
        self.on_stop = on_stop
        self.active = False

    def press(self) -> None:
        self.active = not self.active
        if self.active:
            self.on_start()
        else:
            self.on_stop()

    def reset(self) -> None:
        self.active = False


class _MSG(ctypes.Structure):
    _fields_ = [
        ("hwnd", ctypes.c_void_p),
        ("message", ctypes.c_uint),
        ("wParam", ctypes.c_size_t),
        ("lParam", ctypes.c_ssize_t),
        ("time", ctypes.c_uint32),
        ("pt_x", ctypes.c_long),
        ("pt_y", ctypes.c_long),
    ]


class HotkeySwitch:
    """Registers one system hotkey and calls controller.press() when it fires."""

    def __init__(self, controller: SwitchController, vk: int = VK_F12,
                 modifiers: int = DEFAULT_MODIFIERS, hotkey_id: int = 1):
        if sys.platform != "win32":
            raise OSError("HotkeySwitch is Windows-only")
        self.controller = controller
        self.vk = vk
        self.modifiers = modifiers
        self.hotkey_id = hotkey_id
        self._thread: threading.Thread | None = None
        self._ready = threading.Event()
        self._error: str | None = None
        self._tid: int | None = None
        self._running = False

    def start(self) -> None:
        self._running = True
        self._thread = threading.Thread(target=self._loop, name="coda-assistive-switch", daemon=True)
        self._thread.start()
        self._ready.wait(2.0)
        if self._error:
            raise OSError(self._error)

    def stop(self) -> None:
        self._running = False
        if self._tid is not None:
            try:
                ctypes.windll.user32.PostThreadMessageW(self._tid, WM_QUIT, 0, 0)
            except Exception:
                pass
        if self._thread is not None:
            self._thread.join(timeout=1.0)

    def _loop(self) -> None:
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        user32.RegisterHotKey.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_uint, ctypes.c_uint]
        user32.RegisterHotKey.restype = ctypes.c_int
        user32.UnregisterHotKey.argtypes = [ctypes.c_void_p, ctypes.c_int]
        user32.GetMessageW.argtypes = [ctypes.POINTER(_MSG), ctypes.c_void_p, ctypes.c_uint, ctypes.c_uint]
        user32.GetMessageW.restype = ctypes.c_int
        self._tid = int(kernel32.GetCurrentThreadId())
        if not user32.RegisterHotKey(None, self.hotkey_id, self.modifiers, self.vk):
            self._error = f"could not register hotkey (WinError {ctypes.get_last_error()})"
            self._ready.set()
            return
        self._ready.set()
        msg = _MSG()
        try:
            while self._running:
                r = user32.GetMessageW(ctypes.byref(msg), None, 0, 0)
                if r <= 0:
                    break
                if msg.message == WM_HOTKEY and int(msg.wParam) == self.hotkey_id:
                    try:
                        self.controller.press()
                    except Exception:
                        pass
        finally:
            user32.UnregisterHotKey(None, self.hotkey_id)


def default_toggle_path() -> str:
    base = os.environ.get("XDG_RUNTIME_DIR") or tempfile.gettempdir()
    return os.path.join(base, "coda-assistive.toggle")


def send_toggle(path: str | None = None) -> str:
    """`coda-assistive toggle` — append one byte to the watched file (used by a desktop shortcut)."""
    p = path or default_toggle_path()
    with open(p, "ab") as f:
        f.write(b"x")
    return p


class ToggleFileSwitch:
    """Portable switch for the Linux 'DE custom shortcut -> coda-assistive toggle' route.

    Watches the mtime and size of one small file. A desktop shortcut bound to
    `coda-assistive toggle` appends a byte and the controller toggles the microphone.
    """

    def __init__(self, controller: SwitchController, path: str | None = None, poll: float = 0.05):
        self.controller = controller
        self.path = path or default_toggle_path()
        self.poll = poll
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()
        self._last = None

    def _stamp(self):
        try:
            st = os.stat(self.path)
        except OSError:
            return None
        # size too: two toggles inside one mtime tick (coarse fs timers) still differ
        return (st.st_mtime_ns, st.st_size)

    def start(self) -> None:
        self._stop.clear()
        self._last = self._stamp()
        self._thread = threading.Thread(target=self._loop, name="coda-assistive-toggle", daemon=True)
        self._thread.start()

    def _loop(self) -> None:
        while not self._stop.is_set():
            s = self._stamp()
            if s is not None and s != self._last:
                self._last = s
                try:
                    self.controller.press()
                except Exception:
                    pass
            time.sleep(self.poll)

    def stop(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=1.0)
