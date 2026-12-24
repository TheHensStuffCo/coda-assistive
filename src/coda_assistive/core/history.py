# SPDX-License-Identifier: AGPL-3.0-only
# Copyright (C) 2026 Coda Assistive contributors
"""Undo history: every action is a plain-language line, undoable by name."""
from __future__ import annotations

import time
from dataclasses import dataclass, field


@dataclass
class Action:
    seq: int
    ts: float
    verb: str
    description: str
    before: str
    after: str
    payload: dict = field(default_factory=dict)


class History:
    def __init__(self, clock=time.time, limit: int = 50):
        self.clock = clock
        self.limit = limit
        self._done: list[Action] = []
        self._undone: list[Action] = []
        self._seq = 0

    def record(self, verb: str, description: str, before: str, after: str,
               payload: dict | None = None) -> Action:
        self._seq += 1
        a = Action(self._seq, self.clock(), verb.strip().lower(), description, before, after,
                   dict(payload or {}))
        self._done.append(a)
        if len(self._done) > self.limit:
            self._done = self._done[-self.limit:]
        self._undone.clear()
        return a

    def actions(self) -> list[Action]:
        return list(self._done)

    def clear(self) -> None:
        """Forget both stacks (e.g. when focus moved to a different field)."""
        self._done.clear()
        self._undone.clear()

    def can_redo(self) -> bool:
        return bool(self._undone)

    def undo_last(self) -> Action | None:
        if not self._done:
            return None
        a = self._done.pop()
        self._undone.append(a)
        return a

    def undo_named(self, verb: str) -> list[Action]:
        """Undo the most recent action with this verb (and anything after it).

        Returns the popped actions in pop order (the matched one is last); [] if none.
        Redo stack is cleared for named undo.
        """
        v = (verb or "").strip().lower()
        idx = None
        for i in range(len(self._done) - 1, -1, -1):
            if self._done[i].verb == v:
                idx = i
                break
        if idx is None:
            return []
        popped = list(reversed(self._done[idx:]))
        self._done = self._done[:idx]
        self._undone.clear()
        return popped

    def redo_last(self) -> Action | None:
        if not self._undone:
            return None
        a = self._undone.pop()
        self._done.append(a)
        return a
