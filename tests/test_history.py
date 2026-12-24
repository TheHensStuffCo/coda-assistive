# SPDX-License-Identifier: AGPL-3.0-only
from coda_assistive.core.history import History


def test_record_and_undo_last():
    h = History(clock=lambda: 1.0)
    h.record("insert", "inserted 2 words", "", "hi there")
    b = h.record("fix", 'changed "there" to "their"', "hi there", "hi their")
    assert [x.verb for x in h.actions()] == ["insert", "fix"]
    assert h.undo_last() is b
    assert h.can_redo()
    assert h.redo_last() is b
    assert not h.can_redo()


def test_undo_named():
    h = History(clock=lambda: 1.0)
    h.record("insert", "i", "", "x")
    h.record("fix", "f", "x", "y")
    s = h.record("send", "sent", "y", "y")
    popped = h.undo_named("send")
    assert popped == [s]
    assert [a.verb for a in h.actions()] == ["insert", "fix"]
    assert h.undo_named("send") == []


def test_undo_named_pops_everything_above():
    h = History(clock=lambda: 1.0)
    s = h.record("send", "sent", "", "")
    t = h.record("fix", "fixed", "", "")
    popped = h.undo_named("send")
    assert popped == [t, s]
    assert h.actions() == []


def test_redo_cleared_by_new_action_and_named_undo():
    h = History(clock=lambda: 1.0)
    h.record("insert", "a", "", "a")
    h.undo_last()
    assert h.can_redo()
    h.record("send", "s", "", "")
    assert not h.can_redo()
    h.record("fix", "f", "", "")
    assert h.undo_named("send") and not h.can_redo()


def test_limit():
    h = History(clock=lambda: 1.0, limit=3)
    for i in range(5):
        h.record("insert", str(i), "", "")
    assert [a.description for a in h.actions()] == ["2", "3", "4"]


def test_undo_empty():
    assert History().undo_last() is None
    assert History().redo_last() is None
    assert History().undo_named("send") == []
