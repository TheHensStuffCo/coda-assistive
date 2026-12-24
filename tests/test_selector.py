# SPDX-License-Identifier: AGPL-3.0-only
from coda_assistive.core.selector import find_anchor, paragraphs, sentences, words

TEXT = "Please review the invoice from Acme.\n\nThanks for your help. Call me on Monday."


def test_words_returns_all():
    ws = words("one two, three")
    assert [w.text for w in ws] == ["one", "two", "three"]


def test_the_word_exact_last_occurrence():
    t = "the invoice is here; see the invoice"
    h = find_anchor(t, "the word invoice")
    assert h is not None and h.kind == "word" and h.start == t.rfind("invoice")


def test_word_fuzzy():
    h = find_anchor("the bird is Kestral", "the word Kestrel")
    assert h is not None and h.text == "Kestral"


def test_phrase():
    h = find_anchor(TEXT, "the words your help")
    assert h is not None and h.text == "your help"


def test_sentence_about():
    h = find_anchor(TEXT, "the sentence about invoice")
    assert h is not None and h.text == "Please review the invoice from Acme."


def test_paragraph_about():
    h = find_anchor(TEXT, "the paragraph about Monday")
    assert h is not None and h.kind == "paragraph" and "Call me on Monday" in h.text


def test_sentence_above():
    h = find_anchor(TEXT, "the sentence above Thanks")
    assert h is not None and h.text == "Please review the invoice from Acme."


def test_ordinals():
    assert find_anchor(TEXT, "the first sentence").text == "Please review the invoice from Acme."
    assert find_anchor(TEXT, "the last paragraph").kind == "paragraph"
    assert find_anchor(TEXT, "the fifth sentence") is None


def test_unknown_returns_none():
    assert find_anchor(TEXT, "the paragraph about zebras") is None
    assert find_anchor("hello", "the word xyzzy") is None


def test_paragraph_split():
    assert [p.text for p in paragraphs(TEXT)] == [
        "Please review the invoice from Acme.",
        "Thanks for your help. Call me on Monday.",
    ]
    assert [s.text for s in sentences(TEXT)][-1] == "Call me on Monday."
