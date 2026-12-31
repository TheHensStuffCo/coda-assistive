# SPDX-License-Identifier: AGPL-3.0-only
# Copyright (C) 2026 Coda Assistive contributors
"""Entry point for the PyInstaller-built CodaAssistive.exe (same CLI as `coda-assistive`).

The exe is built as a windowed program, so double-clicking it opens only the
Coda Assistive window - no console. When it is started from a terminal with
arguments (demo, repl, listen, toggle, config, version...), it attaches to the
caller's console so the CLI output still shows there.
"""
from __future__ import annotations

import os
import sys


def _attach_parent_console() -> None:
    """The exe is windowed (sys.stdout is None); give CLI runs the caller's terminal or pipes."""
    if sys.platform == "win32" and (sys.stdout is None or sys.stderr is None):
        try:
            import ctypes
            import msvcrt

            k32 = ctypes.windll.kernel32

            def from_handle(handle_id: int):
                h = k32.GetStdHandle(handle_id)
                if not h or h in (-1, 0):
                    return None
                try:
                    return open(msvcrt.open_osfhandle(h, 0), "w", encoding="utf-8", buffering=1)
                except Exception:
                    return None

            if sys.stdout is None:
                sys.stdout = from_handle(-11)  # STD_OUTPUT_HANDLE
            if sys.stderr is None:
                sys.stderr = from_handle(-12)  # STD_ERROR_HANDLE
            if sys.stdout is None or sys.stderr is None:
                if k32.AttachConsole(-1):  # ATTACH_PARENT_PROCESS (interactive terminal)
                    if sys.stdout is None:
                        sys.stdout = open("CONOUT$", "w", encoding="utf-8", buffering=1)
                    if sys.stderr is None:
                        sys.stderr = open("CONOUT$", "w", encoding="utf-8", buffering=1)
        except Exception:
            pass
    if sys.stdout is None:
        sys.stdout = open(os.devnull, "w", encoding="utf-8")
    if sys.stderr is None:
        sys.stderr = open(os.devnull, "w", encoding="utf-8")


def _hold_running_mutex() -> None:
    """Let the installer and uninstaller see that Coda is running (AppMutex in coda-assistive.iss).

    Windows frees the mutex when the process ends.
    """
    if sys.platform == "win32":
        import ctypes

        ctypes.windll.kernel32.CreateMutexW(None, False, "CodaAssistiveRunning")


def _windowed_error(message: str) -> None:
    if sys.platform == "win32":
        try:
            import ctypes

            ctypes.windll.user32.MessageBoxW(None, message, "Coda Assistive", 0x10)
        except Exception:
            pass


def main() -> int:
    from coda_assistive.cli import main as cli_main

    _attach_parent_console()
    _hold_running_mutex()
    if len(sys.argv) > 1:
        return cli_main()
    # windowed launch (double-click): no console window; show startup errors in a message box
    try:
        return cli_main()
    except Exception as e:  # pragma: no cover - only reachable from the frozen windowed exe
        _windowed_error(f"Coda Assistive could not start:\n{e}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
