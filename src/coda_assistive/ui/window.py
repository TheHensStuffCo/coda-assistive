# SPDX-License-Identifier: AGPL-3.0-only
# Copyright (C) 2026 Coda Assistive contributors
"""Coda Assistive control window (tkinter).

A small always-on-top window: one status line, one response line, one big
Start/Stop button. Enter works too, and on Windows the switch hotkey
(Ctrl+Alt+Shift+F12) is the normal way to toggle the microphone.
"""
from __future__ import annotations

import queue

from .strip import TOKENS, state_color


def button_label(listening: bool, switch_label: str) -> str:
    """Text of the big button: the switch shown is the one the platform uses."""
    return ("Stop  (Enter / " if listening else "Start  (Enter / ") + switch_label + ")"


class ControlWindow:
    """Thread-safe: `status()`, `detail()`, `set_listening()` may be called from worker threads."""

    def __init__(self, on_toggle, on_close, on_save_settings=None,
                 switch_label: str = "Ctrl+Alt+Shift+F12"):
        import tkinter as tk

        self._tk = tk
        self._on_toggle = on_toggle
        self._on_close = on_close
        self._on_save_settings = on_save_settings
        self._switch_label = switch_label
        self._q: "queue.Queue[tuple]" = queue.Queue()
        self._closed = False

        root = tk.Tk()
        root.title("Coda Assistive")
        root.configure(bg=TOKENS["bone"])
        root.geometry("480x280")
        root.minsize(420, 250)
        try:
            root.attributes("-topmost", True)
        except Exception:
            pass
        self._root = root

        tk.Label(root, text="Coda Assistive", fg=TOKENS["ink"], bg=TOKENS["bone"],
                 font=("Segoe UI", 18, "bold"), anchor="w").pack(fill="x", padx=18, pady=(14, 0))
        tk.Label(root, text="Zero keystrokes. Zero clicks. One switch.",
                 fg=TOKENS["slate"], bg=TOKENS["bone"], font=("Segoe UI", 10),
                 anchor="w").pack(fill="x", padx=18)

        row = tk.Frame(root, bg=TOKENS["bone"])
        row.pack(fill="x", padx=18, pady=(18, 0))
        self._dot = tk.Label(row, text="\u25cf", fg=TOKENS["slate"], bg=TOKENS["bone"],
                             font=("Segoe UI", 16))
        self._dot.pack(side="left")
        self._status = tk.Label(row, text="Starting\u2026", fg=TOKENS["ink"], bg=TOKENS["bone"],
                                font=("Segoe UI", 12), anchor="w", justify="left", wraplength=380)
        self._status.pack(side="left", fill="x", expand=True, padx=(10, 0))

        self._detail = tk.Label(root, text="", fg=TOKENS["slate"], bg=TOKENS["bone"],
                                font=("Segoe UI", 10), anchor="nw", justify="left", wraplength=430)
        self._detail.pack(fill="both", expand=True, padx=18, pady=(8, 0))

        btns = tk.Frame(root, bg=TOKENS["bone"])
        btns.pack(pady=(6, 16))
        self._button = tk.Button(btns, text=button_label(False, switch_label),
                                 font=("Segoe UI", 12, "bold"), bg=TOKENS["bottle"], fg=TOKENS["bone"],
                                 activebackground=TOKENS["cobalt"], activeforeground=TOKENS["bone"],
                                 relief="flat", padx=14, pady=8, cursor="hand2", command=self.toggle)
        self._button.pack(side="left")
        if on_save_settings is not None:
            tk.Button(btns, text="Settings\u2026", font=("Segoe UI", 10), bg=TOKENS["bone"],
                      fg=TOKENS["ink"], relief="groove", padx=10, pady=8, cursor="hand2",
                      command=self.open_settings).pack(side="left", padx=(10, 0))

        root.bind("<Return>", lambda _e: self.toggle())
        root.protocol("WM_DELETE_WINDOW", self._close)
        root.after(60, self._poll)

    # -- thread-safe updates ------------------------------------------------
    def status(self, text: str, state: str = "idle") -> None:
        self._q.put(("s", text, state))

    def detail(self, text: str) -> None:
        self._q.put(("d", text, ""))

    def set_listening(self, listening: bool) -> None:
        self._q.put(("b", listening, ""))

    def toggle(self) -> None:
        try:
            self._on_toggle()
        except Exception as e:  # keep the window alive
            self.detail(f"error: {e}")

    def _poll(self) -> None:
        try:
            while True:
                kind, a, b = self._q.get_nowait()
                if kind == "s":
                    self._status.configure(text=a)
                    self._dot.configure(fg=state_color(b))
                elif kind == "d":
                    self._detail.configure(text=a)
                elif kind == "b":
                    if a:
                        self._button.configure(text=button_label(True, self._switch_label),
                                               bg=TOKENS["amber"])
                    else:
                        self._button.configure(text=button_label(False, self._switch_label),
                                               bg=TOKENS["bottle"])
        except queue.Empty:
            pass
        if not self._closed:
            self._root.after(60, self._poll)

    def open_settings(self) -> None:
        """Small settings dialog: speech model and switch hotkey."""
        from tkinter import ttk

        from ..config import MODELS, load_config, parse_hotkey

        tk = self._tk
        cfg = load_config()
        top = tk.Toplevel(self._root)
        top.title("Coda Assistive settings")
        top.configure(bg=TOKENS["bone"])
        top.geometry("400x230")
        top.transient(self._root)
        top.grab_set()

        tk.Label(top, text="Speech model", fg=TOKENS["ink"], bg=TOKENS["bone"],
                 font=("Segoe UI", 10, "bold"), anchor="w").pack(fill="x", padx=16, pady=(14, 0))
        model = tk.StringVar(value=cfg["model"])
        ttk.Combobox(top, textvariable=model, values=MODELS, state="readonly").pack(fill="x", padx=16, pady=(2, 0))

        tk.Label(top, text="Switch hotkey (Windows)", fg=TOKENS["ink"], bg=TOKENS["bone"],
                 font=("Segoe UI", 10, "bold"), anchor="w").pack(fill="x", padx=16, pady=(12, 0))
        hotkey = tk.StringVar(value=cfg["hotkey"])
        tk.Entry(top, textvariable=hotkey, font=("Segoe UI", 10)).pack(fill="x", padx=16, pady=(2, 0))
        msg = tk.Label(top, text="Example: ctrl+alt+shift+f12", fg=TOKENS["slate"], bg=TOKENS["bone"],
                       font=("Segoe UI", 9), anchor="w")
        msg.pack(fill="x", padx=16, pady=(2, 0))

        def save() -> None:
            hk = hotkey.get().strip().lower()
            try:
                parse_hotkey(hk)
            except ValueError as e:
                msg.configure(text=f"Not saved: {e}", fg=TOKENS["amber"])
                return
            self._on_save_settings({"model": model.get().strip(), "hotkey": hk})
            top.destroy()

        row = tk.Frame(top, bg=TOKENS["bone"])
        row.pack(pady=(14, 0))
        tk.Button(row, text="Save", font=("Segoe UI", 10, "bold"), bg=TOKENS["bottle"], fg=TOKENS["bone"],
                  relief="flat", padx=14, pady=6, command=save).pack(side="left")
        tk.Button(row, text="Cancel", font=("Segoe UI", 10), relief="groove", padx=14, pady=6,
                  command=top.destroy).pack(side="left", padx=(10, 0))

    def _close(self) -> None:
        self._closed = True
        try:
            self._on_close()
        finally:
            self._root.destroy()

    def run(self) -> None:
        self._root.mainloop()
