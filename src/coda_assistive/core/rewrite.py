# SPDX-License-Identifier: AGPL-3.0-only
# Copyright (C) 2026 Coda Assistive contributors
"""Offline rewrite operations for a selection. Deterministic heuristics, no model, no network.

v0.2 ships safe deterministic rewrites. A local language model can replace
`apply()` later behind the same interface (always applied as a provisional edit
that `undo` can take back).
"""
from __future__ import annotations

import re

_FILLERS = ("really", "very", "just", "actually", "basically", "quite", "simply", "literally")
_FILLER_RE = re.compile(r"\b(?:" + "|".join(_FILLERS) + r")\b\s*", re.IGNORECASE)
_POLITE_START = re.compile(r"^(please|could you|would you|thank you|thanks)\b", re.IGNORECASE)


def shorten(text: str) -> str:
    """Drop filler words and collapse whitespace."""
    s = re.sub(r"[ \t]+", " ", text.strip())
    s = _FILLER_RE.sub("", s)
    s = re.sub(r"\s+([,.!?;:])", r"\1", s)
    s = re.sub(r"\s+", " ", s).strip()
    if s and s[-1] not in ".!?":
        s += "."
    return s


def polite(text: str) -> str:
    """Prefix a request politely, keeping the sentence intact."""
    s = text.strip()
    if not s or _POLITE_START.match(s):
        return s
    return "Could you please " + s[:1].lower() + s[1:]


def polish(text: str) -> str:
    """Tidy spacing, sentence capitals and terminal punctuation."""
    s = re.sub(r"\s+", " ", text.strip())
    s = re.sub(r"\s+([,.!?;:])", r"\1", s)
    s = re.sub(r"([,.!?;:])(?=[A-Za-z])", r"\1 ", s)
    s = re.sub(r"(^|[.!?]\s+)([a-z])", lambda m: m.group(1) + m.group(2).upper(), s)
    if s and s[-1] not in ".!?":
        s += "."
    return s


_OPS = {"shorten": shorten, "polite": polite, "polish": polish}


def apply(text: str, op: str) -> str | None:
    fn = _OPS.get(op)
    return fn(text) if fn else None
