# SPDX-License-Identifier: AGPL-3.0-only
# Copyright (C) 2026 Coda Assistive contributors
"""The document buffer: text + provisional ('open') spans + low-confidence words."""


from __future__ import annotations

from dataclasses import dataclass


@dataclass
class Span:
    id: int
    start: int
    end: int
    open: bool = True        # True = provisional (dotted underline)
    source: str = "dictated"  # dictated | repair


class Doc:
    def __init__(self, text: str = ""):
        self._text = text
        self.spans: list[Span] = []
        self.uncertain: list[tuple[int, int]] = []   # (start, end) of low-confidence words
        self._next_id = 1

    # -- basics -----------------------------------------------------------------
    @property
    def text(self) -> str:
        return self._text

    def snapshot(self) -> str:
        return self._text

    def restore(self, text: str) -> None:
        self._text = text
        self.spans = []
        self.uncertain = []

    def __len__(self) -> int:
        return len(self._text)

    # -- internal offset maintenance ----------------------------------------------
    def _shift(self, at: int, delta: int) -> None:
        for s in self.spans:
            if s.start >= at:
                s.start += delta
                s.end += delta
            elif s.end > at:
                s.end = max(s.start, s.end + delta)
        moved: list[tuple[int, int]] = []
        for a, b in self.uncertain:
            if a >= at:
                a += delta
                b += delta
            elif b > at:
                b = max(a, b + delta)
            if b > a:
                moved.append((a, b))
        self.uncertain = moved

    # -- edits ----------------------------------------------------------------------
    def insert(self, pos: int, text: str, open: bool = True, source: str = "dictated",
               uncertain_ranges: list[tuple[int, int]] | None = None) -> Span:
        pos = max(0, min(pos, len(self._text)))
        self._text = self._text[:pos] + text + self._text[pos:]
        self._shift(pos, len(text))
        sp = Span(self._next_id, pos, pos + len(text), open, source)
        self._next_id += 1
        self.spans.append(sp)
        for a, b in (uncertain_ranges or []):
            if 0 <= a < b <= len(text):
                self.uncertain.append((pos + a, pos + b))
        self.uncertain.sort()
        return sp

    def append(self, text: str, open: bool = True, source: str = "dictated",
               uncertain_ranges: list[tuple[int, int]] | None = None) -> Span:
        return self.insert(len(self._text), text, open, source, uncertain_ranges)

    def delete(self, start: int, end: int) -> None:
        start = max(0, min(start, len(self._text)))
        end = max(start, min(end, len(self._text)))
        if end <= start:
            return
        self.spans = [s for s in self.spans if not (s.start < end and s.end > start)]
        self.uncertain = [(a, b) for a, b in self.uncertain if not (a < end and b > start)]
        self._text = self._text[:start] + self._text[end:]
        self._shift(end, -(end - start))

    def replace(self, start: int, end: int, text: str, open: bool = False,
                source: str = "repair") -> Span:
        start = max(0, min(start, len(self._text)))
        end = max(start, min(end, len(self._text)))
        self.spans = [s for s in self.spans if not (s.start < end and s.end > start)]
        self.uncertain = [(a, b) for a, b in self.uncertain if not (a < end and b > start)]
        self._text = self._text[:start] + text + self._text[end:]
        self._shift(end, len(text) - (end - start))
        sp = Span(self._next_id, start, start + len(text), open, source)
        self._next_id += 1
        self.spans.append(sp)
        # any leftover uncertain ranges cannot include the new text
        self.uncertain = [(a, b) for a, b in self.uncertain if not (a < start + len(text) and b > start)]
        return sp

    # -- provisional state ------------------------------------------------------------
    def settle_all(self) -> None:
        for s in self.spans:
            s.open = False

    def open_spans(self) -> list[Span]:
        return [s for s in self.spans if s.open and s.end > s.start]

    def last_open_span(self) -> Span | None:
        opens = self.open_spans()
        return max(opens, key=lambda s: s.end) if opens else None

    def last_span(self) -> Span | None:
        return self.spans[-1] if self.spans else None

    def reopen_last(self) -> Span | None:
        sp = self.last_span()
        if sp is not None and sp.end > sp.start:
            sp.open = True
        return sp
