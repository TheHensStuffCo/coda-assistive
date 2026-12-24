# SPDX-License-Identifier: AGPL-3.0-only
from coda_assistive.core.normalizer import apply_spoken_digits, apply_spoken_emails, format_dictation


def test_sentence_punctuation_and_caps():
    assert format_dictation("hello comma this is a test period") == "Hello, this is a test."


def test_question_and_exclamation():
    assert format_dictation("are you there question mark") == "Are you there?"
    assert format_dictation("great job exclamation mark") == "Great job!"


def test_i_becomes_capital():
    assert format_dictation("i think i know period") == "I think I know."


def test_new_paragraph():
    assert format_dictation("first line period new paragraph second line period") == "First line.\n\nSecond line."


def test_quotes():
    assert format_dictation("he said open quote hello close quote period") == 'He said "hello".'


def test_spoken_email():
    assert apply_spoken_emails("maya at gmail dot com") == "maya@gmail.com"
    assert format_dictation("email me at maya at gmail dot com") == "Email me at maya@gmail.com"


def test_spoken_digits():
    assert apply_spoken_digits("five five five one two three four five six seven") == "5551234567"
    assert format_dictation("call five five five one two three four five six seven") == "Call 5551234567"
    assert apply_spoken_digits("one two three") == "one two three"


def test_plain_dictation():
    assert format_dictation("the quick brown fox") == "The quick brown fox"
