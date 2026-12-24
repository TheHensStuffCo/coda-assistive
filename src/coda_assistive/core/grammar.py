# SPDX-License-Identifier: AGPL-3.0-only
# Copyright (C) 2026 Coda Assistive contributors
"""Closed command grammar: one utterance -> one Intent.

Design rules (see docs/THREAT_MODEL.md):
  * command phrases are matched only as the whole utterance (anchored at the head);
  * anything that is not a command is dictation;
  * destructive verbs are NOT handled here - the policy gate decides.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from .normalizer import format_dictation
from .policy import DEFAULT_DESTRUCTIVE


# Confirmation words: 'confirm', 'confirm <verb>', and '<verb> it' for every single-word
# destructive verb - so a gate for 'Buy now' can be confirmed with 'buy it'.
_WORD_VERBS = sorted((v for v in DEFAULT_DESTRUCTIVE if " " not in v), key=len, reverse=True)
_PHRASE_VERBS = sorted((v for v in DEFAULT_DESTRUCTIVE if " " in v), key=len, reverse=True)
_VERB_ALT = "|".join(re.escape(v) for v in _PHRASE_VERBS + _WORD_VERBS)
_CONFIRM_RE = re.compile(
    r"^(?:confirm(?:\s+(?:" + _VERB_ALT + r"))?|go ahead|do it|"
    + "|".join(re.escape(v) + r" it" for v in _WORD_VERBS) + r")$"
)


@dataclass(frozen=True)
class Intent:
    kind: str            # type | fix | act | undo | control | unknown
    action: str
    args: dict = field(default_factory=dict)
    raw: str = ""


_WS = re.compile(r"\s+")


def _clean(raw: str) -> str:
    return _WS.sub(" ", (raw or "").strip())


def _bare(s: str) -> str:
    return s.rstrip(" .!?").strip()


def parse(raw: str) -> Intent:
    """Parse one utterance into an Intent (deterministic, no model)."""
    s = _clean(raw)
    low = _bare(s).lower()
    if not low:
        return Intent("unknown", "empty", {}, raw)

    # --- control words -----------------------------------------------------
    if low in ("stop", "abort", "halt"):
        return Intent("control", "stop", {}, raw)
    if low in ("hold", "wait", "never mind", "cancel"):
        return Intent("control", "hold", {}, raw)
    low_c = low.replace("\u2019", "'").replace("\u2018", "'")
    if _CONFIRM_RE.match(low_c):
        return Intent("control", "confirm", {"word": low_c}, raw)

    # --- literal typing ------------------------------------------------------
    m = re.match(r"^type\s*:?\s+(.+)$", s, re.IGNORECASE)
    if m:
        return Intent("type", "literal", {"text": m.group(1)}, raw)

    m = re.match(r"^spell\s+(.+)$", s, re.IGNORECASE)
    if m:
        toks = m.group(1).split()
        joined = "".join(toks)
        text = joined.upper() if len(toks) > 1 else joined
        return Intent("type", "literal", {"text": text}, raw)

    # --- undo ------------------------------------------------------------------
    m = re.match(r"^undo\s+the\s+(.+)$", low)
    if m:
        return Intent("undo", "named", {"verb": m.group(1).strip()}, raw)
    if re.match(r"^undo(?:\s+(?:that|it|the last (?:thing|action)))?$", low):
        return Intent("undo", "last", {}, raw)
    if re.match(r"^redo(?:\s+(?:that|it))?$", low):
        return Intent("undo", "redo", {}, raw)

    # --- fix -------------------------------------------------------------------
    if re.match(r"^make\s+(?:it|that)\s+(?:more\s+)?polite$", low):
        return Intent("fix", "transform", {"scope": "selection", "op": "polite"}, raw)
    if re.match(r"^make\s+(?:it|that)\s+bullets?$", low):
        return Intent("fix", "transform", {"scope": "selection", "op": "bullets"}, raw)
    m = re.match(r"^(?:make|change|set)\s+(?:that|it|this|the last word)(?:\s+to)?\s+(.+)$", s, re.IGNORECASE)
    if m:
        return Intent("fix", "set_last_word", {"word": m.group(1).strip()}, raw)
    m = re.match(r"^change\s+(.+?)\s+to\s+(.+)$", s, re.IGNORECASE)
    if m:
        return Intent("fix", "replace", {"old": m.group(1).strip(), "new": m.group(2).strip()}, raw)
    m = re.match(r"^replace\s+(.+?)\s+with\s+(.+)$", s, re.IGNORECASE)
    if m:
        return Intent("fix", "replace", {"old": m.group(1).strip(), "new": m.group(2).strip()}, raw)
    m = re.match(r"^(?:no|nope),\s*(?:i meant\s+|i mean\s+)?(.+)$", s, re.IGNORECASE)
    if m:
        return Intent("fix", "set_last_word", {"word": m.group(1).strip()}, raw)
    if re.match(r"^(?:scratch|delete)\s+(?:that|the last (?:sentence|thing|words?))$", low):
        return Intent("fix", "scratch_last", {}, raw)
    if re.match(r"^say\s+(?:that|it)\s+again$", low):
        return Intent("fix", "say_again", {}, raw)
    if re.match(r"^keep\s+(?:that|it)$", low) or re.match(r"^settle(?:\s+that)?$", low):
        return Intent("fix", "settle", {}, raw)
    if re.match(r"^(?:unsettle|reopen)\s+(?:that|it|the last word)$", low):
        return Intent("fix", "unsettle_last", {}, raw)
    if re.match(r"^capitali[sz]e\s+(?:that|the last word)$", low):
        return Intent("fix", "transform", {"scope": "last_word", "op": "capitalize"}, raw)
    if re.match(r"^upper\s?case\s+(?:that|the last word)$", low):
        return Intent("fix", "transform", {"scope": "last_word", "op": "uppercase"}, raw)
    if re.match(r"^lower\s?case\s+(?:that|the last word)$", low):
        return Intent("fix", "transform", {"scope": "last_word", "op": "lowercase"}, raw)
    m = re.match(r"^(?:select|highlight)\s+(.+)$", s, re.IGNORECASE)
    if m:
        return Intent("fix", "select", {"anchor": m.group(1).strip()}, raw)
    if re.match(r"^(?:shorten|polish|tidy)\s+(?:that|it|the selection|this)$", low) or \
       re.match(r"^make\s+(?:it|that)\s+(?:more\s+)?polite$", low):
        if "polite" in low:
            op = "polite"
        elif "shorten" in low:
            op = "shorten"
        else:
            op = "polish"
        return Intent("fix", "transform", {"scope": "selection", "op": op}, raw)
    if re.match(r"^turn\s+(?:that|it|the selection)\s+into\s+bullets$", low) or \
       re.match(r"^make\s+(?:that|it)\s+bullets?$", low) or \
       re.match(r"^bullets?\s+(?:that|it|the selection)$", low):
        return Intent("fix", "transform", {"scope": "selection", "op": "bullets"}, raw)

    # --- act -------------------------------------------------------------------
    if re.match(r"^(?:what can i (?:click|do) here|what can i click|what'?s on screen|list controls)$", low):
        return Intent("act", "list_controls", {}, raw)
    if re.match(r"^read\s+(?:that|it|the last sentence|the selection)\s+back$", low) or \
       re.match(r"^read\s+back\s+(?:that|it|the last sentence|the selection)$", low) or \
       re.match(r"^read\s+the\s+last\s+sentence$", low):
        return Intent("act", "readback", {}, raw)
    m = re.match(r"^(?:click|press)\s+(.+)$", s, re.IGNORECASE)
    if m:
        return Intent("act", "click", {"name": m.group(1).strip()}, raw)
    m = re.match(r"^(?:go to|dictate into|type into|switch to|fill in)\s+(?:the\s+)?(.+?)(?:\s+field)?$", s, re.IGNORECASE)
    if m:
        return Intent("act", "focus_field", {"name": m.group(1).strip()}, raw)

    # --- dictation ---------------------------------------------------------------
    return Intent("type", "dictation", {"text": format_dictation(s)}, raw)
