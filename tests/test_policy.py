# SPDX-License-Identifier: AGPL-3.0-only
from coda_assistive.core.policy import Policy


class Clock:
    def __init__(self):
        self.t = 0.0

    def __call__(self):
        return self.t


def test_destructive_classification():
    p = Policy()
    assert p.is_destructive("send")
    assert p.is_destructive("SEND")
    assert not p.is_destructive("save")


def test_custom_destructive_extends_default():
    p = Policy(destructive=["archive"])
    assert p.is_destructive("archive") and p.is_destructive("send")


def test_open_and_confirm():
    c = Clock()
    p = Policy(clock=c)
    g = p.open("send", "send", 'Send? Say "send it" or "hold".')
    assert p.gate() is g
    outcome, gate = p.resolve("confirm")
    assert outcome == "confirmed" and gate is g
    assert p.gate() is None


def test_hold():
    c = Clock()
    p = Policy(clock=c)
    p.open("delete", "discard", "Discard?")
    outcome, _ = p.resolve("hold")
    assert outcome == "held" and p.gate() is None


def test_other_speech_cancels():
    c = Clock()
    p = Policy(clock=c)
    p.open("send", "send", "Send?")
    outcome, _ = p.resolve("other")
    assert outcome == "cancelled" and p.gate() is None


def test_expiry():
    c = Clock()
    p = Policy(clock=c, ttl=8.0)
    p.open("send", "send", "Send?")
    c.t = 7.9
    assert p.gate() is not None
    c.t = 8.0
    assert p.gate() is None
    assert p.resolve("confirm") == ("none", None)


def test_resolve_without_gate():
    assert Policy().resolve("confirm") == ("none", None)
