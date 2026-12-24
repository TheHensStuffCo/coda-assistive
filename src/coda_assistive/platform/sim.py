# SPDX-License-Identifier: AGPL-3.0-only
# Copyright (C) 2026 Coda Assistive contributors
"""Simulated adapter: drives the demo and the end-to-end tests without touching the OS."""
from __future__ import annotations

from .base import Control, FieldUnreadable, PlatformAdapter

DEFAULT_CONTROLS = [
    Control("send", "Send", verb="send",
            detail="to Dr. Patel's office at patelclinic@example.org",
            done="Sent to Dr. Patel's office at patelclinic@example.org"),
    Control("save", "Save draft"),
    Control("attach", "Attach files"),
    Control("discard", "Discard", verb="delete", detail="this draft", done="Discarded this draft"),
]


class SimAdapter(PlatformAdapter):
    def __init__(self, text: str = "", controls: list[Control] | None = None,
                 fields: list[str] | None = None):
        self.field = text
        self.controls = list(controls) if controls is not None else list(DEFAULT_CONTROLS)
        self.fields = fields or ["Subject", "Body"]
        self.log: list[str] = []
        self.sent: list[Control] = []
        self.focused: str | None = None
        self.unreadable = False       # set True to simulate a field that cannot be read

    def field_key(self) -> str:
        if self.focused:
            return self.focused
        return self.fields[0] if self.fields else ""

    def read_field(self) -> str:
        if self.unreadable:
            raise FieldUnreadable("This field cannot be read.")
        return self.field

    def read_field_text(self) -> str:
        try:
            return self.read_field()
        except FieldUnreadable:
            return ""

    def write_field(self, text: str) -> None:
        self.field = text

    def list_controls(self) -> list[Control]:
        return list(self.controls)

    def invoke_control(self, ctrl: Control) -> str:
        if ctrl.verb == "send":
            self.sent.append(ctrl)
        msg = ctrl.done or f'Clicked "{ctrl.name}"'
        self.log.append(msg)
        return msg

    def undo_control(self, ctrl: Control) -> str:
        if ctrl.verb == "send" and self.sent:
            self.sent.pop()
            msg = "pulled the message back"
        else:
            msg = f'undid "{ctrl.name}"'
        self.log.append(msg)
        return msg

    def focus_field(self, name: str) -> bool:
        n = (name or "").strip().lower()
        for f in self.fields:
            if f.lower() == n or n in f.lower():
                self.focused = f
                self.log.append(f"focus_field:{f}")
                return True
        return False

    def speak(self, text: str) -> None:
        self.log.append(f"speak:{text}")
