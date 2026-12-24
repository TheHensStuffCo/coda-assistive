# SPDX-License-Identifier: AGPL-3.0-only
from coda_assistive.core.rewrite import apply, polite, polish, shorten


def test_shorten_drops_fillers():
    assert shorten("This is really just fine.") == "This is fine."
    assert shorten("  I   actually  agree") == "I agree."


def test_polite_adds_prefix_once():
    assert polite("send me the invoice.") == "Could you please send me the invoice."
    assert polite("Please send it.") == "Please send it."


def test_polish_tidies():
    assert polish("hello ,world  this is  fine") == "Hello, world this is fine."
    assert polish("Already good.") == "Already good."


def test_apply_dispatch():
    assert apply("hi", "nope") is None
    assert apply("hello", "polish") == "Hello."
