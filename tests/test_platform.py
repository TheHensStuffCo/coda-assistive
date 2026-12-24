# SPDX-License-Identifier: AGPL-3.0-only
import pytest

from coda_assistive.app import CodaApp
from coda_assistive.platform.base import Control, verb_for_name
from coda_assistive.platform.sim import SimAdapter


def test_find_control_exact_and_suffix():
    a = SimAdapter()
    assert a.find_control("Send").name == "Send"
    assert a.find_control("send").name == "Send"
    assert a.find_control("the send button").name == "Send"


def test_find_control_substring():
    a = SimAdapter()
    assert a.find_control("attach").name == "Attach files"


def test_find_control_missing():
    assert SimAdapter().find_control("nonexistent") is None


def test_control_defaults():
    c = Control(id="x", name="X")
    assert c.kind == "button" and c.verb is None and c.detail == "" and c.done == ""


def test_sim_invoke_and_undo_send():
    a = SimAdapter()
    send = a.find_control("send")
    assert "Sent to" in a.invoke_control(send)
    assert len(a.sent) == 1
    a.undo_control(send)
    assert a.sent == []


@pytest.mark.parametrize("name,verb", [
    ("Buy now", "buy"),
    ("Place order", "order"),
    ("Yes, delete", "delete"),
    ("Transfer", "transfer"),
    ("Sign out", "sign out"),
    ("Delete draft", "delete"),
    ("Send", "send"),
])
def test_risky_words_are_found_anywhere_in_a_control_name(name, verb):
    assert verb_for_name(name) == verb


@pytest.mark.parametrize("name", ["Save draft", "Attach files", "Refresh", "Go back"])
def test_harmless_names_have_no_verb(name):
    assert verb_for_name(name) is None


@pytest.mark.parametrize("name", ["Buy now", "Place order", "Yes, delete", "Transfer", "Sign out"])
def test_new_risky_controls_only_open_a_gate(name):
    ctrl = Control("c1", name, verb=verb_for_name(name))
    ad = SimAdapter(controls=[ctrl])
    app = CodaApp(ad)
    r = app.handle("click " + name)
    assert r.kind == "gate"
    assert ad.log == []

NEW_RISKY = [
    ("Discard", "discard"), ("Don't save", "don't save"), ("Empty trash", "empty trash"),
    ("Clear all", "clear all"), ("Reset", "reset"), ("Format", "format"),
    ("Overwrite", "overwrite"), ("Replace all", "replace all"), ("Checkout", "checkout"),
    ("Check out", "check out"), ("Log out", "log out"), ("Deactivate", "deactivate"),
    ("Unsubscribe", "unsubscribe"), ("Cancel subscription", "cancel subscription"),
    ("Approve", "approve"), ("Confirm", "confirm"), ("Yes", "yes"), ("OK", "ok"),
]


@pytest.mark.parametrize("name,verb", NEW_RISKY)
def test_more_risky_controls_map_to_their_verb(name, verb):
    assert verb_for_name(name) == verb


@pytest.mark.parametrize("name", [n for n, _ in NEW_RISKY])
def test_more_risky_controls_only_open_a_gate(name):
    ctrl = Control("c1", name, verb=verb_for_name(name))
    ad = SimAdapter(controls=[ctrl])
    app = CodaApp(ad)
    r = app.handle("click " + name)
    assert r.kind == "gate"
    assert ad.log == []


def test_find_control_raises_when_two_controls_share_the_name():
    from coda_assistive.platform.base import AmbiguousControl
    a = SimAdapter(controls=[Control("a", "Send", window="Mail"), Control("b", "Send", window="Chat")])
    with pytest.raises(AmbiguousControl) as ei:
        a.find_control("send")
    assert [c.id for c in ei.value.candidates] == ["a", "b"]
    assert a.find_control("send in chat").id == "b"


def test_number_duplicate_names_in_one_window():
    from coda_assistive.platform.base import number_duplicate_names
    cs = [Control("a", "Delete", window="W"), Control("b", "Delete", window="W"),
          Control("c", "Delete", window="Other"), Control("d", "Save", window="W")]
    number_duplicate_names(cs)
    assert [c.name for c in cs] == ["Delete 1", "Delete 2", "Delete", "Save"]

MORE_RISKY = [
    ("Logout", "logout"), ("Signout", "signout"), ("Reply all", "reply all"),
    ("Empty Recycle Bin", "empty recycle bin"), ("Move to trash", "move to trash"),
    ("Accept", "accept"), ("Agree", "agree"), ("Install", "install"),
    ("Shut down", "shut down"), ("Restart", "restart"),
]


@pytest.mark.parametrize("name,verb", MORE_RISKY)
def test_more_risky_buttons_map_to_their_verb(name, verb):
    assert verb_for_name(name) == verb


@pytest.mark.parametrize("name", [n for n, _ in MORE_RISKY])
def test_more_risky_buttons_only_open_a_gate(name):
    ctrl = Control("c1", name, verb=verb_for_name(name))
    ad = SimAdapter(controls=[ctrl])
    app = CodaApp(ad)
    r = app.handle("click " + name)
    assert r.kind == "gate"
    assert ad.log == []


def test_full_spoken_name_is_matched_before_window_split():
    a = SimAdapter(controls=[
        Control("full", "Delete in Trash", window="Mail"),
        Control("win", "Delete", window="Trash"),
    ])
    assert a.find_control("delete in trash").id == "full"


def test_in_browser_names_match_as_a_whole_name():
    a = SimAdapter(controls=[
        Control("o", "Open in Chrome", window="Notes"),
        Control("e", "Edit in browser", window="Notes"),
    ])
    assert a.find_control("open in chrome").id == "o"
    assert a.find_control("edit in browser").id == "e"
    assert a.find_control("the open in chrome button").id == "o"


def test_spoken_numbers_match_numbered_buttons():
    a = SimAdapter(controls=[Control("a", "Delete 1", verb="delete", window="W"),
                             Control("b", "Delete 2", verb="delete", window="W")])
    assert a.find_control("delete two").id == "b"
    assert a.find_control("delete one").id == "a"


def test_line_break_variants_compare_as_the_same_text():
    from coda_assistive.platform.base import canonical_text, same_text
    assert canonical_text("a\r\nb\rc") == "a\nb\nc"
    assert same_text("a\r\nb", "a\nb")
    assert same_text("a\rb", "a\nb")
    assert same_text("Hello\n", "Hello")
    assert same_text("Hello\r\n", "Hello")
    assert same_text("Hello", "Hello")
    assert same_text("Item\x07Qty", "ItemQty")      # Word table cell mark is not text
    assert not same_text("Hello\n\n", "Hello")        # only one trailing break is ignored
    assert not same_text("Hello", "Hello there")

# ============================================================================
# Round 5: raw line breaks, whole-word matching, spoken numbers > 20,
# new gated verbs
# ============================================================================

MORE_RISKY_2 = [
    ("Withdraw", "withdraw"), ("Sell", "sell"), ("Trade", "trade"), ("Revoke", "revoke"),
    ("Wipe", "wipe"), ("Power off", "power off"), ("Log off", "log off"),
    ("Donate", "donate"), ("Subscribe", "subscribe"), ("Book now", "book now"),
]


@pytest.mark.parametrize("name,verb", MORE_RISKY_2)
def test_round5_risky_buttons_map_to_their_verb(name, verb):
    assert verb_for_name(name) == verb


@pytest.mark.parametrize("name", [n for n, _ in MORE_RISKY_2])
def test_round5_risky_buttons_only_open_a_gate(name):
    ctrl = Control("c1", name, verb=verb_for_name(name))
    ad = SimAdapter(controls=[ctrl])
    app = CodaApp(ad)
    assert app.handle("click " + name).kind == "gate"
    assert ad.log == []


def test_find_control_matches_whole_words_only():
    a = SimAdapter(controls=[Control("r", "Resend code"), Control("u", "Undelete")])
    assert a.find_control("send") is None
    assert a.find_control("delete") is None
    assert a.find_control("undelete").id == "u"


def test_verb_for_name_ignores_words_inside_other_words():
    assert verb_for_name("Resend code") is None
    assert verb_for_name("Undelete") is None


def test_spoken_numbers_above_twenty():
    a = SimAdapter(controls=[Control("a", "Delete 21", verb="delete", window="W"),
                             Control("b", "Delete 45", verb="delete", window="W"),
                             Control("c", "Delete 99", verb="delete", window="W")])
    assert a.find_control("delete twenty one").id == "a"
    assert a.find_control("delete twenty-one").id == "a"
    assert a.find_control("delete forty five").id == "b"
    assert a.find_control("delete ninety-nine").id == "c"


def test_split_trailing_break():
    from coda_assistive.platform.base import split_trailing_break
    assert split_trailing_break("Hello\r\n") == ("Hello", "\r\n")
    assert split_trailing_break("Hello\n") == ("Hello", "\n")
    assert split_trailing_break("Hello\r") == ("Hello", "\r")
    assert split_trailing_break("Hello") == ("Hello", "")
    assert split_trailing_break("Line one\r\nLine two\r\n") == ("Line one\r\nLine two", "\r\n")
