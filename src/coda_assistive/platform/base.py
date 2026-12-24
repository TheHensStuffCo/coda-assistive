# SPDX-License-Identifier: AGPL-3.0-only
# Copyright (C) 2026 Coda Assistive contributors
"""The platform adapter interface (and the Control descriptor)."""
from __future__ import annotations

import re
from abc import ABC, abstractmethod
from dataclasses import dataclass


# The risky words, whether they come first ('Buy now') or later ('Place order', 'Yes, delete').
DESTRUCTIVE_VERB_WORDS = (
    "send", "delete", "close", "submit", "pay", "purchase", "post", "publish",
    "remove", "erase", "uninstall", "quit",
    "buy", "order", "transfer", "sign out",
    "discard", "clear", "reset", "format", "overwrite", "replace", "checkout",
    "deactivate", "unsubscribe", "approve", "confirm", "yes", "ok", "okay",
    "don't save", "empty trash", "clear all", "replace all", "check out",
    "log out", "cancel subscription",
    "logout", "signout", "reply all", "empty recycle bin", "move to trash",
    "accept", "agree", "install", "shut down", "restart",
    "withdraw", "sell", "trade", "revoke", "wipe", "power off", "log off",
    "donate", "subscribe", "book now",
)

_ONES = {"zero": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6,
         "seven": 7, "eight": 8, "nine": 9, "ten": 10, "eleven": 11, "twelve": 12,
         "thirteen": 13, "fourteen": 14, "fifteen": 15, "sixteen": 16,
         "seventeen": 17, "eighteen": 18, "nineteen": 19}
_TENS = {"twenty": 20, "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60,
         "seventy": 70, "eighty": 80, "ninety": 90}


def canonical_text(text: str) -> str:
    """Compare text the way the app reports it.

    \r\n, \r and one trailing line break (often added by the app) are treated as \n / none;
    Word's table cell mark \x07 is not text the user typed, so it is ignored.
    """
    t = (text or "").replace("\r\n", "\n").replace("\r", "\n").replace("\x07", "")
    if t.endswith("\n"):
        t = t[:-1]
    return t


def same_text(a: str, b: str) -> bool:
    """Compare field text ignoring line-ending style and one trailing line break."""
    return canonical_text(a) == canonical_text(b)


def split_trailing_break(text: str) -> tuple[str, str]:
    """Split one trailing line break off raw text: ('Hello', '\\r\\n') from 'Hello\\r\\n'."""
    t = text or ""
    for ending in ("\r\n", "\n", "\r"):
        if t.endswith(ending):
            return t[: -len(ending)], ending
    return t, ""


def _spoken_numbers(text: str) -> str:
    """Replace spoken number words with digits: 'delete two' -> 'delete 2',
    'twenty one' / 'twenty-one' -> '21', 'forty five' -> '45' (up to ninety-nine)."""
    words = list(re.finditer(r"[a-z]+", text))
    out = []
    last = 0
    i = 0
    while i < len(words):
        m = words[i]
        w = m.group(0)
        nxt = words[i + 1] if i + 1 < len(words) else None
        joined = (nxt is not None and nxt.start() in (m.end(), m.end() + 1)
                  and text[m.end():nxt.start()] in ("", "-", " "))
        val = None
        if w in _TENS:
            val = _TENS[w]
            if joined and nxt.group(0) in _ONES and 1 <= _ONES[nxt.group(0)] <= 9:
                val += _ONES[nxt.group(0)]
                i += 1
        elif w in _ONES:
            val = _ONES[w]
        if val is not None:
            out.append(text[last:m.start()])
            out.append(str(val))
            end = words[i].end()
            last = end
        i += 1
    out.append(text[last:])
    return "".join(out)


def _word_match(q: str, name_lower: str) -> bool:
    """q appears in name as whole words ('send' does not match 'Resend code')."""
    if not q:
        return False
    return re.search(r"(?<![a-z0-9])" + re.escape(q) + r"(?![a-z0-9])", name_lower) is not None


def _words(text: str) -> list[str]:
    """Lower-case words; apostrophes are dropped so \"don't\" == \"dont\"."""
    low = (text or "").lower().replace("'", "").replace("\u2019", "").replace("\u2018", "")
    return re.findall(r"[a-z]+", low)


_PHRASE_VERBS = tuple(v for v in DESTRUCTIVE_VERB_WORDS if " " in v)
_WORD_VERBS = frozenset(v for v in DESTRUCTIVE_VERB_WORDS if " " not in v)
# Generic acknowledgment words: only used when no more specific risky word is in the name
# (so 'Yes, delete' stays a 'delete').
_GENERIC_VERBS = frozenset({"yes", "ok", "okay", "confirm", "approve"})


class WriteRefused(RuntimeError):
    """The adapter will not write to the focused field (password field, unknown field)."""


class WrongTextArrived(WriteRefused):
    """Different text from what Coda wrote arrived in the field (e.g. an old clipboard)."""

    def __init__(self, message: str, wrong_text: str = ""):
        super().__init__(message)
        self.wrong_text = wrong_text


class FieldUnreadable(RuntimeError):
    """The focused field exists (or focus is unknown) but its text could not be read."""


class AmbiguousControl(LookupError):
    """More than one control matches the spoken name."""

    def __init__(self, name: str, candidates: list["Control"]):
        self.name = name
        self.candidates = list(candidates)
        super().__init__(f'{len(self.candidates)} controls match "{name}"')


class ActionFailed(RuntimeError):
    """A click/action did not happen; the app reports an error and records no history."""


def verb_for_name(name: str) -> str | None:
    """Map a control name ('Send', 'Yes, delete', 'Place order', ...) to its action verb.

    The risky word is found anywhere in the name; multi-word verbs ('sign out')
    must appear as a contiguous phrase. A specific verb beats a generic one
    ('Yes, delete' -> delete)."""
    words = _words(name)
    for pv in _PHRASE_VERBS:
        parts = _words(pv)
        n = len(parts)
        for i in range(len(words) - n + 1):
            if words[i:i + n] == parts:
                return pv
    hits = [w for w in words if w in _WORD_VERBS]
    specific = [w for w in hits if w not in _GENERIC_VERBS]
    if specific:
        return specific[0]
    return hits[0] if hits else None


@dataclass
class Control:
    id: str
    name: str
    kind: str = "button"
    verb: str | None = None   # action verb, e.g. "send" (used by the policy gate)
    detail: str = ""           # shown in the gate question, e.g. "to Dr. Patel's office"
    done: str = ""             # message returned after invoking
    window: str = ""           # top-level window the control was listed in
    native_name: str = ""      # the accessible's own name (name may be numbered)
    identity: str = ""         # stable id of the actual button: UIA RuntimeId / AT-SPI bus+path
    context: str = ""          # the text of the row the control sits in (e.g. 'Invoice 14')


def number_duplicate_names(controls: list["Control"]) -> list["Control"]:
    """Number same-named controls inside one window: 'Delete 1', 'Delete 2'.

    Controls with the same name in different windows keep the plain name
    (`click delete in trash` tells those apart).
    """
    groups: dict[tuple[str, str], list[Control]] = {}
    for c in controls:
        groups.setdefault((c.window, c.name.lower()), []).append(c)
    for group in groups.values():
        if len(group) > 1:
            for i, c in enumerate(group, 1):
                c.name = f"{c.name} {i}"
    return controls


class PlatformAdapter(ABC):
    @abstractmethod
    def read_field_text(self) -> str: ...

    def read_field(self) -> str:
        """Current text of the focused field.

        "" is a readable, empty field. Raises FieldUnreadable when the field cannot be
        read (nothing focused, password field, no text pattern) - never conflate the two.
        Adapters that cannot tell fall back to read_field_text().
        """
        return self.read_field_text()

    @abstractmethod
    def write_field(self, text: str) -> None: ...

    def write_field_whole(self, text: str) -> None:
        """Write even when this replaces the entire field.

        Only used when the whole field content is Coda's own words (inserted by Coda in an
        otherwise empty field) - e.g. "change hello to goodbye" right after dictation.
        """
        self.write_field(text)

    @abstractmethod
    def list_controls(self) -> list[Control]: ...

    @abstractmethod
    def invoke_control(self, ctrl: Control) -> str: ...

    @abstractmethod
    def undo_control(self, ctrl: Control) -> str: ...

    @abstractmethod
    def focus_field(self, name: str) -> bool: ...

    @abstractmethod
    def speak(self, text: str) -> None: ...

    def field_key(self) -> str | None:
        """Identity of the focused text field ('' when nothing is focused).

        Used to notice that focus moved to another field. None means the adapter
        cannot tell, and the app falls back to a single-field session.
        """
        return None

    @staticmethod
    def _one_or_ambiguous(query: str, matches: list[Control]) -> Control:
        if len(matches) > 1:
            raise AmbiguousControl(query, matches)
        return matches[0]

    def find_control(self, name: str) -> Control | None:
        """Match the full spoken name first ('Open in Chrome', 'Edit in browser').

        Only when no button has that full name is 'name in <window>' read as a
        window filter. Spoken numbers match numbered buttons ('delete two' ->
        'Delete 2'). Raises AmbiguousControl when more than one control matches.
        """
        n = (name or "").strip().lower()
        if n.startswith("the "):
            n = n[4:]
        for suffix in (" button", " link", " field"):
            if n.endswith(suffix):
                n = n[: -len(suffix)]
        ctrls = self.list_controls()
        variants = [n]
        digits = _spoken_numbers(n)
        if digits != n:
            variants.append(digits)

        # 1) the full spoken name, as-is or with numbers spoken as digits
        for q in variants:
            exact = [c for c in ctrls if c.name.lower() == q]
            if exact:
                return self._one_or_ambiguous(q, exact)
        for q in variants:
            sub = [c for c in ctrls if _word_match(q, c.name.lower())]
            if sub:
                return self._one_or_ambiguous(q, sub)

        # 2) only if no button has that full name: 'name in <window>'
        for q in variants:
            if " in " not in q:
                continue
            nm, where = [p.strip() for p in q.rsplit(" in ", 1)]
            if not nm or not where:
                continue
            base_exact = [c for c in ctrls if c.name.lower() == nm]
            base_m = base_exact or [c for c in ctrls if nm and nm in c.name.lower()]
            narrowed = [c for c in base_m
                        if where in (c.window or "").lower() or where in (c.detail or "").lower()]
            if narrowed:
                return self._one_or_ambiguous(q, narrowed)
        return None
