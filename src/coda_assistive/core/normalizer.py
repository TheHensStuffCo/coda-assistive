# SPDX-License-Identifier: AGPL-3.0-only
# Copyright (C) 2026 Coda Assistive contributors
"""Spoken-form normalisation for dictated text. Pure functions, no IO."""
from __future__ import annotations

import re

_DIGIT_WORDS = {
    "zero": "0", "oh": "0", "one": "1", "two": "2", "three": "3", "four": "4",
    "five": "5", "six": "6", "seven": "7", "eight": "8", "nine": "9",
}

# phrase -> (symbol, mode)
#   attach   : glue to the previous word (comma, colon ...)
#   sentence : glue and start a new sentence (period, question mark ...)
#   line     : newline(s) and start a new sentence
#   open-quote / close-quote / open / close : spacing around brackets and quotes
_PUNCT = {
    "comma": (",", "attach"),
    "period": (".", "sentence"),
    "full stop": (".", "sentence"),
    "question mark": ("?", "sentence"),
    "exclamation mark": ("!", "sentence"),
    "exclamation point": ("!", "sentence"),
    "colon": (":", "attach"),
    "semicolon": (";", "attach"),
    "new line": ("\n", "line"),
    "new paragraph": ("\n\n", "line"),
    "open quote": ('"', "open-quote"),
    "close quote": ('"', "close-quote"),
    "open parenthesis": ("(", "open"),
    "close parenthesis": (")", "close"),
    "open paren": ("(", "open"),
    "close paren": (")", "close"),
}

_MAX_PHRASE = 3

_EMAIL_RE = re.compile(
    r"\b([A-Za-z0-9._%+-]+)\s+at\s+([A-Za-z0-9-]+(?:\s+dot\s+[A-Za-z0-9-]+)*)\s+dot\s+([A-Za-z]{2,6})\b"
)

_DIGIT_RUN_RE = re.compile(
    r"\b(?:" + "|".join(_DIGIT_WORDS) + r")(?:[,\s]+(?:" + "|".join(_DIGIT_WORDS) + r")){6,}\b",
    re.IGNORECASE,
)


def apply_spoken_emails(text: str) -> str:
    """'maya at gmail dot com' -> 'maya@gmail.com'."""
    def repl(m: re.Match[str]) -> str:
        local = m.group(1).lower()
        domain = re.sub(r"\s+dot\s+", ".", m.group(2), flags=re.IGNORECASE).lower()
        tld = m.group(3).lower()
        return f"{local}@{domain}.{tld}"

    return _EMAIL_RE.sub(repl, text)


def apply_spoken_digits(text: str) -> str:
    """Runs of seven or more spoken digits ('five five five one two three four') become digits."""
    def repl(m: re.Match[str]) -> str:
        return "".join(_DIGIT_WORDS[w.lower()] for w in re.findall(r"[A-Za-z]+", m.group(0)))

    return _DIGIT_RUN_RE.sub(repl, text)


def _match_punct(words: list[str], i: int) -> tuple[str, str, int] | None:
    """Longest punctuation phrase starting at words[i]."""
    for k in range(_MAX_PHRASE, 0, -1):
        if i + k <= len(words):
            phrase = " ".join(w.lower().strip(".,;:!?\"'") for w in words[i:i + k])
            if phrase in _PUNCT:
                sym, mode = _PUNCT[phrase]
                return sym, mode, k
    return None


def format_dictation(raw: str) -> str:
    """Turn raw dictation words into punctuated, capitalised text.

    Spoken punctuation ('comma', 'period', 'question mark', 'new paragraph', ...) is
    converted, 'i' becomes 'I', sentences are capitalised, and spoken emails / long
    digit runs are normalised.
    """
    words = raw.split()
    out = ""
    cap_next = True
    i = 0
    n = len(words)
    while i < n:
        hit = _match_punct(words, i)
        if hit is not None:
            sym, mode, k = hit
            if mode == "attach":
                out = out.rstrip() + sym
                cap_next = False
            elif mode == "sentence":
                out = out.rstrip() + sym
                cap_next = True
            elif mode == "line":
                out = out.rstrip() + sym
                cap_next = True
            elif mode == "open-quote":
                if out and not out.endswith(("\n", " ")):
                    out += " "
                out += sym
                cap_next = False
            elif mode == "close-quote":
                out = out.rstrip() + sym
                cap_next = False
            elif mode == "open":
                if out and not out.endswith(("\n", " ")):
                    out += " "
                out += sym
                cap_next = False
            elif mode == "close":
                out = out.rstrip() + sym
                cap_next = False
            i += k
            continue

        w = words[i]
        low = w.lower().strip(".,;:!?\"'")
        if low in ("i", "i'm", "i've", "i'll", "i'd"):
            w = "I" + w[1:]
        elif cap_next and w:
            w = w[0].upper() + w[1:]
        if out and not out.endswith(("\n", " ", "(", '"')):
            out += " "
        out += w
        cap_next = w.rstrip("\"')").endswith((".", "!", "?"))
        i += 1

    out = out.strip()
    out = apply_spoken_emails(out)
    out = apply_spoken_digits(out)
    return out
