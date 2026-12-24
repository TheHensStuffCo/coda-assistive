# SPDX-License-Identifier: AGPL-3.0-only
from coda_assistive.core.buffer import Doc


def test_append_creates_open_span():
    d = Doc()
    sp = d.append("hello there")
    assert d.text == "hello there"
    assert sp.open and (sp.start, sp.end) == (0, 11)
    assert d.open_spans() == [sp]
    assert d.last_open_span() is sp


def test_settle_all():
    d = Doc()
    d.append("hello")
    d.settle_all()
    assert d.open_spans() == []
    assert d.last_open_span() is None


def test_insert_before_shifts_spans():
    d = Doc()
    a = d.append("world")          # [0,5)
    d.insert(0, "hello ")          # shifts to [6,11)
    assert d.text == "hello world"
    assert (a.start, a.end) == (6, 11)


def test_append_after_does_not_move_previous():
    d = Doc()
    a = d.append("one ")
    b = d.append("two")
    assert (a.start, a.end) == (0, 4) and (b.start, b.end) == (4, 7)


def test_replace_removes_overlapping_span_and_adds_closed():
    d = Doc()
    d.append("from there office", uncertain_ranges=[(5, 10)])
    d.replace(5, 10, "their")
    assert d.text == "from their office"
    assert d.open_spans() == []
    assert d.uncertain == []
    sp = d.last_span()
    assert d.text[sp.start:sp.end] == "their"
    assert not sp.open


def test_replace_shifts_later_spans():
    d = Doc()
    d.append("one")
    b = d.append(" two")
    d.replace(0, 3, "1")
    assert d.text == "1 two"
    assert (b.start, b.end) == (1, 5)
    assert d.text[b.start:b.end] == " two"


def test_uncertain_ranges_shift():
    d = Doc()
    d.append("hello")
    d.insert(0, "oh ")
    d.append(" there", uncertain_ranges=[(1, 6)])
    assert d.uncertain == [(9, 14)]
    d.insert(0, "x")
    assert d.uncertain == [(10, 15)]


def test_delete_removes_span_and_uncertain():
    d = Doc()
    d.append("keep ")
    s = d.append("drop this", uncertain_ranges=[(0, 4)])
    d.delete(s.start, s.end)
    assert d.text == "keep "
    assert d.uncertain == []
    assert [d.text[x.start:x.end] for x in d.open_spans()] == ["keep "]


def test_reopen_last():
    d = Doc()
    d.append("hello")
    d.settle_all()
    sp = d.reopen_last()
    assert sp is not None and sp.open


def test_restore_clears_spans():
    d = Doc()
    d.append("hello")
    d.restore("new")
    assert d.text == "new" and d.spans == [] and d.uncertain == []
