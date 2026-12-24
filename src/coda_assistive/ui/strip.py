# SPDX-License-Identifier: AGPL-3.0-only
# Copyright (C) 2026 Coda Assistive contributors
"""The speech strip: a 64 px, no-activate, always-on-top overlay (tkinter prototype).

Design tokens are locked in docs/ACCESSIBILITY.md. One line of text + a state
dot; `post()` is thread-safe. States: idle | listening | gate | ok | error.
"""
from __future__ import annotations

import queue

TOKENS = {
    "ink": "#141A17",
    "bone": "#EEF0E8",
    "slate": "#5B6660",
    "bottle": "#0F3D2E",
    "cobalt": "#1F4FD8",
    "amber": "#B45309",
}
_HEIGHT = 64
_STATE_COLOR = {
    "idle": TOKENS["slate"],
    "listening": TOKENS["cobalt"],
    "gate": TOKENS["amber"],
    "ok": TOKENS["bottle"],
    "error": TOKENS["amber"],
}


def state_color(state: str) -> str:
    return _STATE_COLOR.get(state, TOKENS["slate"])


class Strip:
    """A borderless bottom-centre overlay. Thread-safe updates via `post()`."""

    def __init__(self, width: int = 760, height: int = _HEIGHT, font_family: str = "Segoe UI"):
        import tkinter as tk
        self._tk = tk
        self._q: "queue.Queue[tuple[str, str]]" = queue.Queue()
        self._width = width
        self._root = tk.Tk()
        self._root.overrideredirect(True)
        self._root.attributes("-topmost", True)
        try:
            self._root.attributes("-alpha", 0.97)
        except Exception:
            pass
        sw = self._root.winfo_screenwidth()
        sh = self._root.winfo_screenheight()
        self._root.geometry(f"{width}x{height}+{(sw - width) // 2}+{sh - height - 48}")
        self._root.configure(bg=TOKENS["bone"])
        frame = tk.Frame(self._root, bg=TOKENS["bone"])
        frame.pack(fill="both", expand=True, padx=14, pady=8)
        self._dot = tk.Label(frame, text="\u25cf", fg=TOKENS["slate"], bg=TOKENS["bone"],
                             font=(font_family, 13))
        self._dot.pack(side="left")
        self._label = tk.Label(frame, text="", fg=TOKENS["ink"], bg=TOKENS["bone"], anchor="w",
                               font=(font_family, 13))
        self._label.pack(side="left", fill="x", expand=True, padx=(10, 0))
        self._root.withdraw()
        self._root.after(60, self._poll)

    def post(self, text: str, state: str = "idle") -> None:
        self._q.put((text, state))

    def _poll(self) -> None:
        try:
            while True:
                text, state = self._q.get_nowait()
                self._label.configure(text=text)
                self._dot.configure(fg=state_color(state))
                if not text:
                    self._root.withdraw()
                else:
                    self._root.deiconify()
                    self._root.lift()
        except queue.Empty:
            pass
        self._root.after(60, self._poll)

    def run(self) -> None:
        self._root.mainloop()

    def close(self) -> None:
        try:
            self._root.after(0, self._root.destroy)
        except Exception:
            pass
