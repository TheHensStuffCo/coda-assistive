# SPDX-License-Identifier: AGPL-3.0-only
# Copyright (C) 2026 Coda Assistive contributors
"""Semantic anchors: point at text by meaning, not by coordinate.

Examples of anchors handled by find_anchor():
  "the word Kestrel" / "the word that sounds like Kestrel"
  "the words follow up"
  "the sentence about the invoice" / "the sentence above Thanks"
  "the paragraph about the invoice"
  "the second sentence" / "the last paragraph"
"""

from __future__ import annotations

import difflib
import re
from dataclasses import dataclass

_WORD_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9'_-]*")
_SENT_RE = re.compile(r"[^.!?\n]+[.!?]*")
_STOP = {"the", "a", "an", "about", "of", "with", "that", "my", "to", "in", "on",
         "sentence", "paragraph", "word", "words", "phrase"}
_ORDINALS = {"first": 0, "second": 1, "third": 2, "fourth": 3, "fifth": 4}


@dataclass(frozen=True)
class Hit:
    kind: str   # word | phrase | sentence | paragraph
    start: int
    end: int
    text: str


def words(text: str) -> list[Hit]:
    return [Hit("word", m.start(), m.end(), m.group(0)) for m in _WORD_RE.finditer(text)]


def sentences(text: str) -> list[Hit]:
    out: list[Hit] = []
    for m in _SENT_RE.finditer(text):
        a, b = m.start(), m.end()
        while a < b and text[a].isspace():
            a += 1
        while b > a and text[b - 1].isspace():
            b -= 1
        if b > a and any(ch.isalnum() for ch in text[a:b]):
            out.append(Hit("sentence", a, b, text[a:b]))
    return out


def paragraphs(text: str) -> list[Hit]:
    out: list[Hit] = []
    start = 0

    def add(a: int, b: int) -> None:
        while a < b and text[a].isspace():
            a += 1
        while b > a and text[b - 1].isspace():
            b -= 1
        if b > a and any(ch.isalnum() for ch in text[a:b]):
            out.append(Hit("paragraph", a, b, text[a:b]))

    for m in re.finditer(r"\n\s*\n", text):
        add(start, m.start())
        start = m.end()
    add(start, len(text))
    return out


def _find_phrase(text: str, phrase: str) -> Hit | None:
    if not phrase:
        return None
    i = text.lower().find(phrase.lower())
    if i < 0:
        return None
    return Hit("phrase", i, i + len(phrase), text[i:i + len(phrase)])


def _best(query: str, segs: list[Hit]) -> Hit | None:
    toks = [t for t in _WORD_RE.findall(query.lower()) if t not in _STOP] or _WORD_RE.findall(query.lower())
    if not toks or not segs:
        return None
    scored: list[tuple[float, Hit]] = []
    for s in segs:
        low = s.text.lower()
        overlap = sum(1 for t in toks if t in low)
        if overlap:
            ratio = difflib.SequenceMatcher(None, query.lower(), low).ratio()
            scored.append((overlap + ratio, s))
    if not scored:
        return None
    scored.sort(key=lambda x: x[0], reverse=True)
    return scored[0][1]


def find_anchor(text: str, anchor: str) -> Hit | None:
    """Resolve a spoken anchor to a span of `text`. Returns None when unsure."""
    a = (anchor or "").strip().strip("\"'").strip()
    if not a:
        return None
    al = a.lower()

    m = re.match(r"^(?:the\s+)?(first|second|third|fourth|fifth|last)\s+(word|sentence|paragraph)$", al)
    if m:
        segs = {"word": words, "sentence": sentences, "paragraph": paragraphs}[m.group(2)](text)
        if not segs:
            return None
        if m.group(1) == "last":
            return segs[-1]
        idx = _ORDINALS[m.group(1)]
        return segs[idx] if idx < len(segs) else None

    m = re.match(r"^(?:the\s+)?word\s+(?:that\s+sounds\s+like\s+|sounds\s+like\s+)?(.+)$", a, re.IGNORECASE)
    if m:
        term = m.group(1).strip().strip("\"'").lower()
        ws = words(text)
        exact = [w for w in ws if w.text.lower() == term]
        if exact:
            return exact[-1]
        names = [w.text.lower() for w in ws]
        close = difflib.get_close_matches(term, names, n=1, cutoff=0.55)
        if close:
            hits = [w for w in ws if w.text.lower() == close[0]]
            return hits[-1]
        return None

    m = re.match(r"^(?:the\s+)?(?:words|phrase)\s+(.+)$", a, re.IGNORECASE)
    if m:
        return _find_phrase(text, m.group(1).strip().strip("\"'"))

    m = re.match(r"^(?:the\s+)?sentence\s+above\s+(.+)$", a, re.IGNORECASE)
    if m:
        ref = _find_phrase(text, m.group(1).strip().strip("\"'"))
        if ref is None:
            return None
        ss = sentences(text)
        for i, s in enumerate(ss):
            if s.start <= ref.start < s.end:
                return ss[i - 1] if i > 0 else None
        after = [i for i, s in enumerate(ss) if s.start >= ref.end]
        return ss[after[0] - 1] if after and after[0] > 0 else None

    m = re.match(r"^(?:the\s+)?sentence\s+(?:about|with|containing|that mentions|on)\s+(.+)$", a, re.IGNORECASE)
    if m:
        return _best(m.group(1), sentences(text))

    m = re.match(r"^(?:the\s+)?paragraph\s+(?:about|with|containing|that mentions|on)\s+(.+)$", a, re.IGNORECASE)
    if m:
        return _best(m.group(1), paragraphs(text))

    return _find_phrase(text, a)
