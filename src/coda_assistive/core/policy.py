# SPDX-License-Identifier: AGPL-3.0-only
# Copyright (C) 2026 Coda Assistive contributors
"""Policy: destructive verbs need a spoken gate; the gate expires and any other speech cancels it."""
from __future__ import annotations

import time
from dataclasses import dataclass


@dataclass
class Gate:
    verb: str
    target: str
    question: str
    created: float
    expires_at: float
    ttl: float = 8.0
    target_name: str = ""     # control name when the gate opened (must still match on confirm)
    target_window: str = ""   # window when the gate opened (must still match on confirm)
    target_identity: str = "" # stable button identity (UIA RuntimeId / AT-SPI bus+path)
    target_context: str = ""  # row text the button sat in when the gate opened


# Rule: a destructive verb never executes on a bare utterance. A distinct second
# gate word (outside the dictation vocabulary) confirms it. Any other speech cancels.
DEFAULT_DESTRUCTIVE = frozenset({
    "send", "delete", "close", "pay", "submit", "purchase", "buy", "order", "remove",
    "erase", "uninstall", "quit", "sign out", "transfer", "post", "publish",
    "discard", "clear", "reset", "format", "overwrite", "replace", "checkout",
    "deactivate", "unsubscribe", "approve", "confirm", "yes", "ok", "okay",
    "don't save", "empty trash", "clear all", "replace all", "check out",
    "log out", "cancel subscription",
    "withdraw", "sell", "trade", "revoke", "wipe", "power off", "log off",
    "donate", "subscribe", "book now",
    "logout", "signout", "reply all", "empty recycle bin", "move to trash",
    "accept", "agree", "install", "shut down", "restart",
})


class Policy:
    def __init__(self, clock=time.monotonic, ttl: float = 8.0, destructive=None):
        self.clock = clock
        self.ttl = ttl
        self.destructive = set(DEFAULT_DESTRUCTIVE) | {v.lower() for v in (destructive or ())}
        self._gate: Gate | None = None

    def is_destructive(self, verb: str) -> bool:
        return (verb or "").strip().lower() in self.destructive

    def gate(self) -> Gate | None:
        """Current live gate, dropping it first if it has expired."""
        if self._gate is not None and self.clock() >= self._gate.expires_at:
            self._gate = None
        return self._gate

    def open(self, verb: str, target: str, question: str,
             target_name: str = "", target_window: str = "",
             target_identity: str = "", target_context: str = "") -> Gate:
        now = self.clock()
        self._gate = Gate(verb=verb, target=target, question=question, created=now,
                          expires_at=now + self.ttl, ttl=self.ttl,
                          target_name=target_name, target_window=target_window,
                          target_identity=target_identity, target_context=target_context)
        return self._gate

    def resolve(self, kind: str) -> tuple[str, Gate | None]:
        """kind: 'confirm' | 'hold' | 'other'.

        Returns (outcome, gate) where outcome is confirmed | held | cancelled | none.
        """
        g = self.gate()
        if g is None:
            return "none", None
        if kind == "confirm":
            self._gate = None
            return "confirmed", g
        if kind == "hold":
            self._gate = None
            return "held", g
        self._gate = None
        return "cancelled", g
