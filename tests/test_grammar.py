# SPDX-License-Identifier: AGPL-3.0-only
import pytest

from coda_assistive.core.grammar import parse


@pytest.mark.parametrize("utt,kind,action", [
    ("click send", "act", "click"),
    ("press the save button", "act", "click"),
    ("what can i click here", "act", "list_controls"),
    ("read that back", "act", "readback"),
    ("go to the subject field", "act", "focus_field"),
    ("make that their", "fix", "set_last_word"),
    ("change that to their", "fix", "set_last_word"),
    ("change there to their", "fix", "replace"),
    ("replace there with their", "fix", "replace"),
    ("no, i meant their", "fix", "set_last_word"),
    ("scratch that", "fix", "scratch_last"),
    ("scratch the last sentence", "fix", "scratch_last"),
    ("say that again", "fix", "say_again"),
    ("keep that", "fix", "settle"),
    ("unsettle that", "fix", "unsettle_last"),
    ("capitalize that", "fix", "transform"),
    ("select the paragraph about the invoice", "fix", "select"),
    ("make it more polite", "fix", "transform"),
    ("shorten that", "fix", "transform"),
    ("turn that into bullets", "fix", "transform"),
    ("undo that", "undo", "last"),
    ("undo the send", "undo", "named"),
    ("redo", "undo", "redo"),
    ("hold", "control", "hold"),
    ("stop", "control", "stop"),
    ("confirm send", "control", "confirm"),
    ("send it", "control", "confirm"),
    ("buy it", "control", "confirm"),
    ("order it", "control", "confirm"),
    ("transfer it", "control", "confirm"),
    ("confirm sign out", "control", "confirm"),
    ("confirm order", "control", "confirm"),
    ("discard it", "control", "confirm"),
    ("reset it", "control", "confirm"),
    ("confirm clear all", "control", "confirm"),
    ("confirm don't save", "control", "confirm"),
    ("type hello world", "type", "literal"),
    ("the quick brown fox", "type", "dictation"),
])
def test_classification(utt, kind, action):
    i = parse(utt)
    assert (i.kind, i.action) == (kind, action)


def test_replace_args():
    assert parse("change there to their").args == {"old": "there", "new": "their"}
    assert parse("replace there with their").args == {"old": "there", "new": "their"}


def test_make_that_args():
    assert parse("make that their").args["word"] == "their"
    assert parse("change that to their").args["word"] == "their"


def test_click_keeps_phrase_for_adapter_matching():
    assert parse("click the send button").args["name"] == "the send button"


def test_select_keeps_anchor():
    assert parse("select the paragraph about the invoice").args["anchor"] == "the paragraph about the invoice"


def test_dictation_punctuation():
    assert parse("hello comma world period").args["text"] == "Hello, world."


def test_literal_is_unchanged():
    assert parse("type period").args["text"] == "period"


def test_transforms():
    assert parse("make it more polite").args == {"scope": "selection", "op": "polite"}
    assert parse("shorten that").args == {"scope": "selection", "op": "shorten"}
    assert parse("turn that into bullets").args == {"scope": "selection", "op": "bullets"}


def test_confirm_word_is_carried():
    assert parse("send it").args["word"] == "send it"
    assert parse("confirm delete").args["word"] == "confirm delete"


def test_focus_field_name():
    assert parse("go to the subject field").args["name"] == "subject"


def test_empty_utterance():
    assert parse("   ").kind == "unknown"


def test_more_confirmation_phrases():
    from coda_assistive.core.grammar import parse
    for phrase in ("accept it", "restart it", "install it", "agree it", "logout it"):
        it = parse(phrase)
        assert (it.kind, it.action) == ("control", "confirm"), phrase
    for phrase in ("confirm reply all", "confirm shut down", "confirm move to trash",
                   "confirm empty recycle bin"):
        it = parse(phrase)
        assert (it.kind, it.action) == ("control", "confirm"), phrase
