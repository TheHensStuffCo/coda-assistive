# SPDX-License-Identifier: AGPL-3.0-only
import sys

import pytest

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="Windows-only adapter")


def test_clipboard_roundtrip():
    from coda_assistive.platform.windows import clipboard_get, clipboard_set
    try:
        old = clipboard_get()
    except OSError:
        pytest.skip("no clipboard on this session (headless CI)")
    try:
        clipboard_set("coda clipboard test 123")
        assert clipboard_get() == "coda clipboard test 123"
    finally:
        clipboard_set(old)


def test_verb_detection_for_destructive_control_names():
    from coda_assistive.platform.windows import _verb_for_name
    assert _verb_for_name("Send") == "send"
    assert _verb_for_name("Send draft") == "send"
    assert _verb_for_name("Delete") == "delete"
    assert _verb_for_name("Save draft") is None
    assert _verb_for_name("Attach") is None


def test_adapter_constructs_and_reads_safely():
    from coda_assistive.platform.windows import WindowsAdapter
    a = WindowsAdapter()
    assert isinstance(a.read_field_text(), str)
    ctrls = a.list_controls()
    assert isinstance(ctrls, list)
    for c in ctrls[:5]:
        assert c.name


# --- write_field: password / unidentified fields, paste fallback ---------------------

class FakeTop:
    Name = "Compose"
    NativeWindowHandle = 42


class FakeValuePattern:
    def __init__(self, readonly=False, value=""):
        self.IsReadOnly = readonly
        self.Value = value
        self.set: list[str] = []

    def SetValue(self, text):
        self.set.append(text)
        self.Value = text


class FakeRange:
    """Minimal UIA TextRange over a state dict {"text", "sel_start", "sel_end"}."""

    def __init__(self, state, start=0, end=None):
        self.state = state if isinstance(state, dict) else {"text": state}
        self.start = start
        self.end = len(self.state["text"]) if end is None else end

    def GetText(self, n=-1):
        return self.state["text"][self.start:self.end]

    def Clone(self):
        return FakeRange(self.state, self.start, self.end)

    def MoveEndpointByRange(self, src_end, other, target_end):
        pos = other.start if target_end == 0 else other.end
        if src_end == 0:
            self.start = pos
        else:
            self.end = pos
        return True

    def MoveEndpointByUnit(self, end_point, unit, count):
        cur = self.start if end_point == 0 else self.end
        new = max(0, min(len(self.state["text"]), cur + count))
        if end_point == 0:
            new = min(new, self.end)
            self.start = new
        else:
            new = max(new, self.start)
            self.end = new
        return abs(new - cur)

    def Select(self):
        self.state["sel_start"] = self.start
        self.state["sel_end"] = self.end
        return True

    def FindText(self, text, backward, ignoreCase):
        seg = self.state["text"][self.start:self.end]
        hay = seg.lower() if ignoreCase else seg
        needle = text.lower() if ignoreCase else text
        idx = hay.rfind(needle) if backward else hay.find(needle)
        if idx < 0:
            return None
        b = self.start + idx
        return FakeRange(self.state, b, b + len(text))


class FakeTextPattern:
    def __init__(self, text):
        self.state = text if isinstance(text, dict) else {"text": text}
        self.DocumentRange = FakeRange(self.state, 0, len(self.state["text"]))

    def GetSelection(self):
        s = self.state
        if "sel_start" in s:
            return [FakeRange(s, s["sel_start"], s.get("sel_end", s["sel_start"]))]
        return [FakeRange(s, len(s["text"]), len(s["text"]))]     # caret at the end


class FakeControl:
    ClassName = "Edit"           # a known plain Win32 Edit control unless a subclass says otherwise

    def __init__(self, name="Body", tname="EditControl", is_password=False, vp=None):
        self.Name = name
        self.ControlTypeName = tname
        self.IsPassword = is_password
        self._vp = vp
        self.clicks = 0

    def GetValuePattern(self):
        return self._vp

    def Click(self):
        self.clicks += 1

    def GetTopLevelControl(self):
        return FakeTop()


class ReadableNoVP(FakeControl):
    """A text control with no ValuePattern: text is read through TextPattern."""

    def __init__(self, text="Old body", state=None):
        super().__init__()
        self.state = state if state is not None else {"text": text}

    def GetValuePattern(self):
        return None

    def GetTextPattern(self):
        return FakeTextPattern(self.state)


class RichDoc(FakeControl):
    """A rich document control: formatting, a table and a picture, no ValuePattern."""

    def __init__(self, state):
        super().__init__(tname="DocumentControl")
        self.state = state

    def GetValuePattern(self):
        return None

    def GetTextPattern(self):
        return FakeTextPattern(self.state)


RICH = ("Quarterly report with a bold title\r\n\r\n"
        "Item\tQty\r\nWidgets\t4\r\n\r\n"
        "[Picture: chart.png]\r\nEnd of memo")


def _hook_paste(monkeypatch, state, events, paste_effect=None):
    from coda_assistive.platform import windows

    def cget():
        return state["clip"]

    def cset(t):
        events.append(("set", t))
        state["clip"] = t

    def ctrl_a():
        events.append(("all",))
        state["selected"] = True

    def ctrl_v():
        events.append(("paste", state["clip"]))
        if paste_effect is not None:
            paste_effect(state)
        elif state.get("selected"):
            state["text"] = state["clip"]
        else:
            txt = state["text"]
            s = state.get("sel_start", len(txt))
            e = state.get("sel_end", s)
            state["text"] = txt[:s] + state["clip"] + txt[e:]
            if "sel_start" in state:
                state["sel_start"] = state["sel_end"] = s + len(state["clip"])

    def ctrl_delete():
        events.append(("delete",))
        txt = state["text"]
        s = state.get("sel_start", len(txt))
        e = state.get("sel_end", s)
        state["text"] = txt[:s] + txt[e:]
        state["sel_start"] = state["sel_end"] = s

    monkeypatch.setattr(windows, "clipboard_get", cget)
    monkeypatch.setattr(windows, "clipboard_set", cset)
    monkeypatch.setattr(windows, "send_ctrl_a", ctrl_a, raising=False)
    monkeypatch.setattr(windows, "send_ctrl_v", ctrl_v)
    monkeypatch.setattr(windows, "send_delete", ctrl_delete, raising=False)
    monkeypatch.setattr(windows, "clipboard_has_other_formats", lambda: False, raising=False)


def _win_adapter(monkeypatch, focused):
    from coda_assistive.platform.windows import WindowsAdapter
    a = WindowsAdapter()
    monkeypatch.setattr(a, "_focused", lambda: focused)
    return a


def test_write_field_refuses_password_field_on_every_path(monkeypatch):
    from coda_assistive.platform import windows
    from coda_assistive.platform.base import WriteRefused
    vp = FakeValuePattern()
    ctrl = FakeControl(is_password=True, vp=vp)
    a = _win_adapter(monkeypatch, ctrl)
    calls = []
    monkeypatch.setattr(windows, "clipboard_set", lambda t: calls.append(("set", t)))
    monkeypatch.setattr(windows, "clipboard_get", lambda: "kept")
    monkeypatch.setattr(windows, "send_ctrl_v", lambda: calls.append(("paste",)))
    monkeypatch.setattr(windows, "send_ctrl_a", lambda: calls.append(("all",)), raising=False)
    with pytest.raises(WriteRefused):
        a.write_field("secret")
    assert vp.set == []
    assert calls == []


def test_write_field_refuses_when_field_cannot_be_identified(monkeypatch):
    from coda_assistive.platform import windows
    from coda_assistive.platform.base import WriteRefused
    calls = []
    monkeypatch.setattr(windows, "clipboard_set", lambda t: calls.append(("set", t)))
    monkeypatch.setattr(windows, "clipboard_get", lambda: "kept")
    monkeypatch.setattr(windows, "send_ctrl_v", lambda: calls.append(("paste",)))
    monkeypatch.setattr(windows, "send_ctrl_a", lambda: calls.append(("all",)), raising=False)

    # nothing focused
    a = _win_adapter(monkeypatch, None)
    with pytest.raises(WriteRefused):
        a.write_field("text")
    assert calls == []

    # IsPassword missing: cannot tell whether it is a password field
    class Bare:
        ControlTypeName = "EditControl"

    a = _win_adapter(monkeypatch, Bare())
    with pytest.raises(WriteRefused):
        a.write_field("text")
    assert calls == []

    # not a text field at all (e.g. a button has focus)
    btn = FakeControl(tname="ButtonControl", vp=FakeValuePattern())
    a = _win_adapter(monkeypatch, btn)
    with pytest.raises(WriteRefused):
        a.write_field("text")
    assert calls == []


def test_paste_fallback_inserts_only_the_new_text_at_the_cursor(monkeypatch):
    state = {"clip": "user clip", "selected": False, "text": "Old body"}
    ctrl = ReadableNoVP(state=state)
    a = _win_adapter(monkeypatch, ctrl)
    events = []
    _hook_paste(monkeypatch, state, events)

    a.write_field("Old body again")
    assert state["text"] == "Old body again"
    assert state["clip"] == "user clip"            # the user's clipboard is put back
    assert ("all",) not in events                   # never select-all on the paste path
    assert [e[1] for e in events if e[0] == "paste"] == [" again"]


def test_paste_fallback_only_inserts_new_text_in_a_rich_document(monkeypatch):
    state = {"clip": "user clip", "selected": False, "text": RICH}
    events = []
    _hook_paste(monkeypatch, state, events)
    a = _win_adapter(monkeypatch, RichDoc(state))

    a.write_field(RICH + " Added line.")
    assert state["text"] == RICH + " Added line."
    assert ("all",) not in events
    assert [e[1] for e in events if e[0] == "paste"] == [" Added line."]
    assert state["clip"] == "user clip"


def test_paste_fallback_refuses_to_replace_a_rich_document(monkeypatch):
    from coda_assistive.platform.base import WriteRefused

    state = {"clip": "user clip", "selected": False, "text": RICH}
    events = []
    _hook_paste(monkeypatch, state, events)
    a = _win_adapter(monkeypatch, RichDoc(state))

    with pytest.raises(WriteRefused) as ei:
        a.write_field("A completely different document")
    msg = str(ei.value).lower()
    assert "replace" in msg or "whole" in msg
    assert state["text"] == RICH
    assert events == []


def test_paste_fallback_reports_when_the_insert_did_not_arrive(monkeypatch):
    from coda_assistive.platform.base import WriteRefused

    state = {"clip": "user clip", "selected": False, "text": RICH}
    events = []
    _hook_paste(monkeypatch, state, events, paste_effect=lambda s: None)
    a = _win_adapter(monkeypatch, RichDoc(state))
    a.PASTE_WAIT_SECONDS = 0.3

    with pytest.raises(WriteRefused) as ei:
        a.write_field(RICH + " Added line.")
    msg = str(ei.value).lower()
    assert "never appeared" in msg and "clipboard" in msg
    assert state["text"] == RICH
    assert state["clip"] == " Added line."      # Coda's words left on the clipboard


def test_paste_fallback_failure_after_field_changed_does_not_say_nothing_written(monkeypatch):
    from coda_assistive.platform.base import WriteRefused

    state = {"clip": "user clip", "selected": False, "text": RICH}
    events = []

    def garbled(s):
        s["text"] = RICH + " Add"          # only part of the text arrived

    _hook_paste(monkeypatch, state, events, paste_effect=garbled)
    clock = _virtual_time(monkeypatch)
    a = _win_adapter(monkeypatch, RichDoc(state))

    with pytest.raises(WriteRefused) as ei:
        a.write_field(RICH + " Added line.")
    assert "nothing was written" not in str(ei.value).lower()
    assert "never appeared" in str(ei.value).lower()
    assert state["text"] == RICH + " Add"
    assert state["clip"] == " Added line."


def test_write_field_reads_back_after_setvalue(monkeypatch):
    from coda_assistive.platform.base import WriteRefused

    class SilentVP(FakeValuePattern):
        def SetValue(self, text):
            self.set.append(text)          # never changes Value

    vp = SilentVP(value="old")
    a = _win_adapter(monkeypatch, FakeControl(vp=vp))
    with pytest.raises(WriteRefused):
        a.write_field("new text")
    assert vp.set == ["new text"]


def test_setvalue_failure_after_field_changed_does_not_say_nothing_written(monkeypatch):
    from coda_assistive.platform.base import WriteRefused

    class TruncVP(FakeValuePattern):
        def SetValue(self, text):
            self.set.append(text)
            self.Value = text[:3]

    vp = TruncVP(value="old")
    a = _win_adapter(monkeypatch, FakeControl(vp=vp))
    with pytest.raises(WriteRefused) as ei:
        a.write_field("new text")
    assert "nothing was written" not in str(ei.value).lower()


def test_write_field_accepts_a_trailing_line_break_from_the_app(monkeypatch):
    class CRLFVP(FakeValuePattern):
        def SetValue(self, text):
            self.set.append(text)
            self.Value = text.replace("\n", "\r\n") + "\r\n"

    vp = CRLFVP(value="Hello\r\n")
    a = _win_adapter(monkeypatch, FakeControl(vp=vp))
    a.write_field("Hello world")
    assert vp.set == ["Hello world"]


def test_paste_fallback_leaves_non_text_clipboard_alone(monkeypatch):
    from coda_assistive.platform import windows
    from coda_assistive.platform.base import WriteRefused

    a = _win_adapter(monkeypatch, ReadableNoVP("Old body"))
    calls = []
    monkeypatch.setattr(windows, "clipboard_has_other_formats", lambda: True, raising=False)
    monkeypatch.setattr(windows, "clipboard_set", lambda t: calls.append(t))
    monkeypatch.setattr(windows, "send_ctrl_v", lambda: calls.append("paste"))
    with pytest.raises(WriteRefused):
        a.write_field("Old body more")
    assert calls == []


# --- invoke_control: the button must still match before it is clicked ---------------

def test_invoke_control_cancels_when_name_or_window_changed(monkeypatch):
    from coda_assistive.platform.base import ActionFailed, Control
    a = _win_adapter(monkeypatch, None)

    obj = FakeControl(name="Discard")
    a._by_id = {"uia-1": obj}
    with pytest.raises(ActionFailed) as ei:
        a.invoke_control(Control(id="uia-1", name="Send", verb="send", window="Compose"))
    assert obj.clicks == 0 and "cancel" in str(ei.value).lower()

    obj2 = FakeControl(name="Send")
    a._by_id = {"uia-1": obj2}
    with pytest.raises(ActionFailed) as ei:
        a.invoke_control(Control(id="uia-1", name="Send", verb="send", window="Other window"))
    assert obj2.clicks == 0 and "cancel" in str(ei.value).lower()

    r = a.invoke_control(Control(id="uia-1", name="Send", verb="send", window="Compose"))
    assert obj2.clicks == 1 and "Clicked" in r


# --- same-named buttons in one window are numbered (Windows) -----------------------

class FakeUia:
    def __init__(self, name="", tname="ButtonControl", children=None, rid=None):
        self.Name = name
        self.ControlTypeName = tname
        self.IsPassword = False
        self._children = list(children or [])
        self.clicks = 0
        self._rid = rid if rid is not None else (id(self),)
        self._top = self

    def GetChildren(self):
        return list(self._children)

    def GetTopLevelControl(self):
        return self._top

    def GetRuntimeId(self):
        return self._rid

    def Click(self):
        self.clicks += 1


def _uia_win(monkeypatch, children):
    from coda_assistive.platform.windows import WindowsAdapter
    top = FakeUia("Sheet", "WindowControl")
    top._children = list(children)
    for ch in children:
        ch._top = top
    a = WindowsAdapter()
    monkeypatch.setattr(a, "_focused", lambda: top)
    return a, top


def test_windows_controls_carry_runtime_id_identity(monkeypatch):
    b1 = FakeUia("Delete", "ButtonControl", rid=(1, 100))
    b2 = FakeUia("Delete", "ButtonControl", rid=(1, 101))
    a, _ = _uia_win(monkeypatch, [b1, b2])
    a._auto = object()
    ctrls = a.list_controls()
    assert [c.name for c in ctrls] == ["Delete 1", "Delete 2"]
    assert ctrls[0].identity and ctrls[1].identity
    assert ctrls[0].identity != ctrls[1].identity
    assert "100" in ctrls[0].identity and "101" in ctrls[1].identity


def test_windows_invoke_follows_runtime_id_when_positions_shift(monkeypatch):
    b1 = FakeUia("Delete", "ButtonControl", rid=(1, 100))
    b2 = FakeUia("Delete", "ButtonControl", rid=(1, 101))
    a, top = _uia_win(monkeypatch, [b1, b2])
    a._auto = object()
    c2 = a.list_controls()[1]
    assert c2.name == "Delete 2"
    b0 = FakeUia("Archive", "ButtonControl", rid=(1, 99))
    top._children = [b0, b1, b2]      # ids shift; the old id now belongs to another button
    for ch in (b0, b1, b2):
        ch._top = top
    a.list_controls()
    r = a.invoke_control(c2)
    assert "Clicked" in r
    assert b2.clicks == 1 and b1.clicks == 0 and b0.clicks == 0


def test_same_named_buttons_in_one_window_are_numbered_on_windows(monkeypatch):
    from coda_assistive.platform.windows import WindowsAdapter
    b1 = FakeUia("Delete", "ButtonControl")
    b2 = FakeUia("Delete", "ButtonControl")
    other = FakeUia("Other window", "WindowControl", children=[FakeUia("Delete", "ButtonControl")])
    top = FakeUia("Compose", "WindowControl", children=[])
    for ch in (b1, b2):
        ch.GetTopLevelControl = lambda t=top: t
    top._children = [b1, b2]
    a = WindowsAdapter()
    a._auto = object()
    monkeypatch.setattr(a, "_focused", lambda: top)
    ctrls = a.list_controls()
    names = [c.name for c in ctrls]
    assert names == ["Delete 1", "Delete 2"]
    assert all(c.window == "Compose" for c in ctrls)
    # after re-listing (find_control lists again) the numbers are stable and invoke works
    c2 = a.find_control("delete 2")
    assert c2.name == "Delete 2"
    assert "Clicked" in a.invoke_control(c2)
    assert b2.clicks == 1 and b1.clicks == 0


# --- read_field: empty field vs unreadable field, and no write when unreadable ---------

def test_read_field_separates_empty_from_unreadable(monkeypatch):
    from coda_assistive.platform.base import FieldUnreadable

    # nothing focused -> unreadable
    a = _win_adapter(monkeypatch, None)
    with pytest.raises(FieldUnreadable):
        a.read_field()

    # a password field -> unreadable
    a = _win_adapter(monkeypatch, FakeControl(is_password=True, vp=FakeValuePattern()))
    with pytest.raises(FieldUnreadable):
        a.read_field()

    # a text field whose text cannot be obtained -> unreadable
    class NoText(FakeControl):
        def GetValuePattern(self):
            return None

    a = _win_adapter(monkeypatch, NoText())
    with pytest.raises(FieldUnreadable):
        a.read_field()

    # a readable text field with no text -> empty string, not an error
    a = _win_adapter(monkeypatch, FakeControl(vp=FakeValuePattern(value="")))
    assert a.read_field() == ""

    a = _win_adapter(monkeypatch, FakeControl(vp=FakeValuePattern(value="hello")))
    assert a.read_field() == "hello"

    # no ValuePattern but a readable TextPattern -> text
    a = _win_adapter(monkeypatch, ReadableNoVP("from text pattern"))
    assert a.read_field() == "from text pattern"


def test_write_field_refuses_when_field_could_not_be_read(monkeypatch):
    from coda_assistive.platform import windows
    from coda_assistive.platform.base import WriteRefused

    calls = []
    monkeypatch.setattr(windows, "clipboard_set", lambda t: calls.append(("set", t)))
    monkeypatch.setattr(windows, "clipboard_get", lambda: "kept")
    monkeypatch.setattr(windows, "send_ctrl_v", lambda: calls.append(("paste",)))
    monkeypatch.setattr(windows, "send_ctrl_a", lambda: calls.append(("all",)), raising=False)
    monkeypatch.setattr(windows, "clipboard_has_other_formats", lambda: False, raising=False)

    # no ValuePattern and no TextPattern: cannot read -> no SetValue, no select-all, no paste
    class NoText(FakeControl):
        def GetValuePattern(self):
            return None

    a = _win_adapter(monkeypatch, NoText())
    with pytest.raises(WriteRefused):
        a.write_field("hidden")
    assert calls == []

    # SetValue exists but the current value cannot be read -> still refuse
    class UnreadableVP:
        IsReadOnly = False

        def __init__(self):
            self.set = []

        @property
        def Value(self):
            raise RuntimeError("no value")

        def SetValue(self, text):
            self.set.append(text)

    vp = UnreadableVP()
    a = _win_adapter(monkeypatch, FakeControl(vp=vp))
    with pytest.raises(WriteRefused):
        a.write_field("hidden")
    assert vp.set == [] and calls == []


# ============================================================================
# Round 5: rich fields, selection / cursor checks, clipboard guard
# ============================================================================

class StateVP:
    """A ValuePattern whose Value mirrors the shared state dict."""

    def __init__(self, state):
        self.state = state
        self.set = []
        self.IsReadOnly = False

    @property
    def Value(self):
        return self.state["text"]

    def SetValue(self, text):
        self.set.append(text)
        self.state["text"] = text


class TextBox(FakeControl):
    """Editable control fake backed by a state dict with a caret selection."""

    def __init__(self, state, tname="DocumentControl", cls="", vp=None, top=None):
        super().__init__(tname=tname, vp=vp)
        self.state = state
        self.ClassName = cls
        self._top = top

    def GetTextPattern(self):
        return FakeTextPattern(self.state)

    def GetTopLevelControl(self):
        return self._top if self._top is not None else FakeTop()


def _hook_paste_cursor(monkeypatch, state, events):
    """Paste inserts at the caret; records events; never touches selected text."""
    from coda_assistive.platform import windows

    def cget():
        return state["clip"]

    def cset(t):
        events.append(("set", t))
        state["clip"] = t

    def ctrl_a():
        events.append(("all",))

    def ctrl_v():
        events.append(("paste", state["clip"]))
        pos = state.get("sel_start", len(state["text"]))
        end = state.get("sel_end", pos)
        delta = state["clip"]
        state["text"] = state["text"][:pos] + delta + state["text"][end:]
        state["sel_start"] = state["sel_end"] = pos + len(delta)

    def ctrl_delete():
        events.append(("delete",))
        pos = state.get("sel_start", len(state["text"]))
        end = state.get("sel_end", pos)
        state["text"] = state["text"][:pos] + state["text"][end:]
        state["sel_start"] = state["sel_end"] = pos

    monkeypatch.setattr(windows, "clipboard_get", cget)
    monkeypatch.setattr(windows, "clipboard_set", cset)
    monkeypatch.setattr(windows, "send_ctrl_a", ctrl_a, raising=False)
    monkeypatch.setattr(windows, "send_ctrl_v", ctrl_v)
    monkeypatch.setattr(windows, "send_delete", ctrl_delete, raising=False)
    monkeypatch.setattr(windows, "clipboard_has_other_formats", lambda: False, raising=False)


def test_rich_edit_control_never_uses_setvalue(monkeypatch):
    state = {"text": "Bold intro\r\nsecond line", "sel_start": 26, "sel_end": 26, "clip": "x"}
    vp = StateVP(state)
    ctrl = TextBox(state, tname="EditControl", cls="RichEdit20WPT", vp=vp)
    events = []
    _hook_paste_cursor(monkeypatch, state, events)
    a = _win_adapter(monkeypatch, ctrl)
    a.write_field("Bold intro\r\nsecond line more")
    assert vp.set == []                                # SetValue never used on a RichEdit
    assert state["text"] == "Bold intro\r\nsecond line more"
    assert a.last_write_method == "paste"


def test_web_editor_never_uses_setvalue(monkeypatch):
    class ChromeTop(FakeTop):
        ClassName = "Chrome_WidgetWin_1"

    state = {"text": "web line", "sel_start": 8, "sel_end": 8, "clip": "x"}
    vp = StateVP(state)
    ctrl = TextBox(state, tname="EditControl", cls="Edit", vp=vp, top=ChromeTop())
    events = []
    _hook_paste_cursor(monkeypatch, state, events)
    a = _win_adapter(monkeypatch, ctrl)
    a.write_field("web line added")
    assert vp.set == []                                # a web editor is rich: no SetValue
    assert state["text"] == "web line added"


def test_document_control_never_uses_setvalue(monkeypatch):
    state = {"text": "doc text", "sel_start": 8, "sel_end": 8, "clip": "x"}
    vp = StateVP(state)
    ctrl = TextBox(state, tname="DocumentControl", cls="", vp=vp)
    events = []
    _hook_paste_cursor(monkeypatch, state, events)
    a = _win_adapter(monkeypatch, ctrl)
    a.write_field("doc text more")
    assert vp.set == []
    assert state["text"] == "doc text more"


def test_plain_edit_control_may_still_use_setvalue(monkeypatch):
    state = {"text": "plain", "sel_start": 5, "sel_end": 5, "clip": "x"}
    vp = StateVP(state)
    ctrl = TextBox(state, tname="EditControl", cls="Edit", vp=vp)
    a = _win_adapter(monkeypatch, ctrl)
    a.write_field("plain replaced")
    assert vp.set == ["plain replaced"]
    assert a.last_write_method == "setvalue"


def test_paste_refuses_when_text_is_selected(monkeypatch):
    from coda_assistive.platform.base import WriteRefused
    state = {"text": "Keep this text", "sel_start": 0, "sel_end": 4, "clip": "x"}
    ctrl = TextBox(state, tname="DocumentControl")
    events = []
    _hook_paste_cursor(monkeypatch, state, events)
    a = _win_adapter(monkeypatch, ctrl)
    with pytest.raises(WriteRefused) as ei:
        a.write_field("Keep this text plus")
    msg = str(ei.value).lower()
    assert "selected" in msg
    assert state["text"] == "Keep this text"
    assert events == []


def test_paste_in_the_middle_reports_success_and_keeps_the_rest(monkeypatch):
    state = {"text": "Hello world", "sel_start": 6, "sel_end": 6, "clip": "x"}
    ctrl = TextBox(state, tname="DocumentControl")
    events = []
    _hook_paste_cursor(monkeypatch, state, events)
    a = _win_adapter(monkeypatch, ctrl)
    a.write_field("Hello brave world")            # insertion between "Hello " and "world"
    assert state["text"] == "Hello brave world"
    assert state["sel_start"] == len("Hello brave ")
    assert [e[1] for e in events if e[0] == "paste"] == ["brave "]
    assert a.last_write_method == "paste"


def test_refused_replacement_tells_the_user_about_ctrl_z(monkeypatch):
    from coda_assistive.platform.base import WriteRefused
    state = {"text": "Bold line", "sel_start": 0, "sel_end": 0, "clip": "x"}
    ctrl = TextBox(state, tname="DocumentControl")
    events = []
    _hook_paste_cursor(monkeypatch, state, events)
    a = _win_adapter(monkeypatch, ctrl)
    with pytest.raises(WriteRefused) as ei:
        a.write_field("Totally different text")
    assert "ctrl+z" in str(ei.value).lower()


def test_paste_refuses_if_clipboard_changed_before_pasting(monkeypatch):
    from coda_assistive.platform import windows
    from coda_assistive.platform.base import WriteRefused
    state = {"text": "Old body", "sel_start": 8, "sel_end": 8, "clip": "user clip"}
    calls = []

    def cget():
        return state["clip"]

    def cset(t):
        calls.append(("set", t))
        state["clip"] = t
        if t == " again":            # Coda put its words in; then another app copied something
            state["clip"] = "other app text"

    monkeypatch.setattr(windows, "clipboard_get", cget)
    monkeypatch.setattr(windows, "clipboard_set", cset)
    monkeypatch.setattr(windows, "send_ctrl_a", lambda: calls.append(("all",)), raising=False)
    monkeypatch.setattr(windows, "send_ctrl_v", lambda: calls.append(("paste",)))
    monkeypatch.setattr(windows, "clipboard_has_other_formats", lambda: False, raising=False)
    a = _win_adapter(monkeypatch, TextBox(state, tname="DocumentControl"))
    with pytest.raises(WriteRefused) as ei:
        a.write_field("Old body again")
    assert "clipboard" in str(ei.value).lower()
    assert ("paste",) not in calls
    assert state["clip"] == "other app text"     # the newer clipboard is left alone
    assert state["text"] == "Old body"


def test_restore_does_not_overwrite_a_newer_clipboard(monkeypatch):
    from coda_assistive.platform import windows
    state = {"text": "Old body", "sel_start": 8, "sel_end": 8, "clip": "user clip"}
    calls = []

    def cget():
        return state["clip"]

    def cset(t):
        calls.append(("set", t))
        state["clip"] = t

    def ctrl_v():
        calls.append(("paste",))
        pos = state["sel_start"]
        delta = state["clip"]
        state["text"] = state["text"][:pos] + delta + state["text"][pos:]
        state["sel_start"] = state["sel_end"] = pos + len(delta)
        state["clip"] = "newer copy"              # copied during the paste

    monkeypatch.setattr(windows, "clipboard_get", cget)
    monkeypatch.setattr(windows, "clipboard_set", cset)
    monkeypatch.setattr(windows, "send_ctrl_a", lambda: calls.append(("all",)), raising=False)
    monkeypatch.setattr(windows, "send_ctrl_v", ctrl_v)
    monkeypatch.setattr(windows, "clipboard_has_other_formats", lambda: False, raising=False)
    a = _win_adapter(monkeypatch, TextBox(state, tname="DocumentControl"))
    a.write_field("Old body again")
    assert state["text"] == "Old body again"
    assert state["clip"] == "newer copy"          # old clipboard not restored over it
def test_write_field_refuses_when_focus_moved_after_read(monkeypatch):
    from coda_assistive.platform import windows
    from coda_assistive.platform.base import WriteRefused
    state = {"text": "Old", "sel_start": 3, "sel_end": 3, "clip": "x"}
    ctrl = TextBox(state, tname="DocumentControl")
    other = FakeControl(name="Other")
    seq = [ctrl, other]
    a = _win_adapter(monkeypatch, ctrl)
    monkeypatch.setattr(a, "_focused", lambda: seq.pop(0) if seq else other)
    events = []
    _hook_paste_cursor(monkeypatch, state, events)
    with pytest.raises(WriteRefused) as ei:
        a.write_field("Old more")
    assert "focus moved" in str(ei.value).lower()
    assert state["text"] == "Old"
    assert events == []


# ============================================================================
# Round 6: rich-field range corrections, QTextEdit/unknown edit = rich
# ============================================================================

def test_qtextedit_is_treated_as_rich_and_never_uses_setvalue(monkeypatch):
    state = {"text": "plain", "sel_start": 5, "sel_end": 5, "clip": "x"}
    vp = StateVP(state)
    ctrl = TextBox(state, tname="EditControl", cls="QTextEdit", vp=vp)
    events = []
    _hook_paste_cursor(monkeypatch, state, events)
    a = _win_adapter(monkeypatch, ctrl)
    assert a._is_rich_field(ctrl)
    a.write_field("plain more")
    assert vp.set == []
    assert state["text"] == "plain more"
    assert a.last_write_method == "paste"


def test_unknown_edit_control_is_treated_as_rich(monkeypatch):
    state = {"text": "plain", "sel_start": 5, "sel_end": 5, "clip": "x"}
    vp = StateVP(state)
    ctrl = TextBox(state, tname="EditControl", cls="", vp=vp)
    events = []
    _hook_paste_cursor(monkeypatch, state, events)
    a = _win_adapter(monkeypatch, ctrl)
    assert a._is_rich_field(ctrl)
    a.write_field("plain more")
    assert vp.set == []
    assert state["text"] == "plain more"


def test_known_plain_edit_control_is_not_rich(monkeypatch):
    state = {"text": "plain", "sel_start": 5, "sel_end": 5, "clip": "x"}
    vp = StateVP(state)
    ctrl = TextBox(state, tname="EditControl", cls="Edit", vp=vp)
    a = _win_adapter(monkeypatch, ctrl)
    assert not a._is_rich_field(ctrl)


def test_rich_change_x_to_y_selects_only_that_range_and_pastes(monkeypatch):
    from coda_assistive.app import CodaApp
    state = {"text": "Line one\r\nLine two\r\n", "sel_start": 0, "sel_end": 0, "clip": "user clip"}
    ctrl = TextBox(state, tname="DocumentControl")
    events = []
    _hook_paste_cursor(monkeypatch, state, events)
    a = _win_adapter(monkeypatch, ctrl)
    app = CodaApp(a)
    r = app.handle("change two to three")
    assert r.kind == "ok"
    assert state["text"] == "Line one\r\nLine three\r\n"
    assert [e[1] for e in events if e[0] == "paste"] == ["three"]
    assert state["clip"] == "user clip"
    assert a.last_write_method == "paste"


def test_rich_make_that_changes_only_the_last_word(monkeypatch):
    from coda_assistive.app import CodaApp
    state = {"text": "Hello", "sel_start": 5, "sel_end": 5, "clip": "user clip"}
    ctrl = TextBox(state, tname="DocumentControl")
    events = []
    _hook_paste_cursor(monkeypatch, state, events)
    a = _win_adapter(monkeypatch, ctrl)
    app = CodaApp(a)
    assert app.handle("world").kind == "ok"
    assert state["text"] == "Hello World"
    r = app.handle("make that there")
    assert r.kind == "ok"
    assert state["text"] == "Hello There"
    assert [e[1] for e in events if e[0] == "paste"] == [" World", "There"]


def test_rich_scratch_that_deletes_only_the_last_insertion(monkeypatch):
    from coda_assistive.app import CodaApp
    state = {"text": "Hello", "sel_start": 5, "sel_end": 5, "clip": "user clip"}
    ctrl = TextBox(state, tname="DocumentControl")
    events = []
    _hook_paste_cursor(monkeypatch, state, events)
    a = _win_adapter(monkeypatch, ctrl)
    app = CodaApp(a)
    assert app.handle("world").kind == "ok"
    r = app.handle("scratch that")
    assert r.kind == "ok"
    assert state["text"] == "Hello"
    assert ("delete",) in events
    assert [e[1] for e in events if e[0] == "paste"] == [" World"]
    assert a.last_write_method == "delete"


def test_rich_undo_of_own_last_insertion_deletes_only_that_text(monkeypatch):
    from coda_assistive.app import CodaApp
    state = {"text": "Line one\r\n", "sel_start": 8, "sel_end": 8, "clip": "user clip"}
    ctrl = TextBox(state, tname="DocumentControl")
    events = []
    _hook_paste_cursor(monkeypatch, state, events)
    a = _win_adapter(monkeypatch, ctrl)
    app = CodaApp(a)
    assert app.handle("world").kind == "ok"
    assert state["text"] == "Line one World\r\n"
    r = app.handle("undo that")
    assert r.kind == "ok" and "undid" in r.message.lower()
    assert state["text"] == "Line one\r\n"
    assert ("delete",) in events
    assert state["clip"] == "user clip"


def test_rich_correction_refuses_when_selection_readback_is_not_the_expected_words(monkeypatch):
    from coda_assistive.platform.base import WriteRefused
    state = {"text": "Line one\r\nLine two\r\n", "sel_start": 0, "sel_end": 0, "clip": "user clip"}
    events = []

    class LyingTextPattern(FakeTextPattern):
        def GetSelection(self):
            sels = super().GetSelection()
            s = sels[0]
            return [FakeRange(self.state, max(0, s.start - 1), s.end)]

    class LyingBox(TextBox):
        def GetTextPattern(self):
            return LyingTextPattern(self.state)

    ctrl = LyingBox(state, tname="DocumentControl")
    _hook_paste_cursor(monkeypatch, state, events)
    a = _win_adapter(monkeypatch, ctrl)
    with pytest.raises(WriteRefused) as ei:
        a.write_field("Line one\r\nLine three\r\n")
    assert "nothing was changed" in str(ei.value).lower()
    assert state["text"] == "Line one\r\nLine two\r\n"
    assert [e for e in events if e[0] in ("paste", "delete")] == []


def test_rich_correction_refuses_when_focus_moves_before_paste(monkeypatch):
    from coda_assistive.platform.base import WriteRefused
    state = {"text": "Line one\r\nLine two\r\n", "sel_start": 0, "sel_end": 0, "clip": "user clip"}
    ctrl = TextBox(state, tname="DocumentControl")
    other = FakeControl(name="Other")
    events = []
    _hook_paste_cursor(monkeypatch, state, events)
    a = _win_adapter(monkeypatch, ctrl)
    seq = [ctrl, ctrl, ctrl, ctrl, other, other]
    monkeypatch.setattr(a, "_focused", lambda: seq.pop(0) if seq else other)
    with pytest.raises(WriteRefused) as ei:
        a.write_field("Line one\r\nLine three\r\n")
    msg = str(ei.value).lower()
    assert "focus" in msg or "selection" in msg
    assert state["text"] == "Line one\r\nLine two\r\n"
    assert [e for e in events if e[0] in ("paste", "delete")] == []
    assert state["clip"] == "user clip"


def test_rich_correction_refuses_if_clipboard_changed_before_paste(monkeypatch):
    from coda_assistive.platform import windows
    from coda_assistive.platform.base import WriteRefused
    state = {"text": "Line one\r\nLine two\r\n", "sel_start": 0, "sel_end": 0, "clip": "user clip"}
    calls = []

    def cget():
        return state["clip"]

    def cset(t):
        calls.append(("set", t))
        state["clip"] = t
        if t == "three":
            state["clip"] = "other app text"

    monkeypatch.setattr(windows, "clipboard_get", cget)
    monkeypatch.setattr(windows, "clipboard_set", cset)
    monkeypatch.setattr(windows, "send_ctrl_a", lambda: calls.append(("all",)), raising=False)
    monkeypatch.setattr(windows, "send_ctrl_v", lambda: calls.append(("paste",)))
    monkeypatch.setattr(windows, "send_delete", lambda: calls.append(("delete",)), raising=False)
    monkeypatch.setattr(windows, "clipboard_has_other_formats", lambda: False, raising=False)
    a = _win_adapter(monkeypatch, TextBox(state, tname="DocumentControl"))
    with pytest.raises(WriteRefused) as ei:
        a.write_field("Line one\r\nLine three\r\n")
    assert "clipboard" in str(ei.value).lower()
    assert ("paste",) not in calls and ("delete",) not in calls
    assert state["text"] == "Line one\r\nLine two\r\n"
    assert state["clip"] == "other app text"

def test_rich_caret_at_start_insert_then_scratch_removes_the_same_words(monkeypatch):
    from coda_assistive.app import CodaApp
    state = {"text": "Line one\r\nLine two\r\n", "sel_start": 0, "sel_end": 0, "clip": "user clip"}
    ctrl = TextBox(state, tname="DocumentControl")
    events = []
    _hook_paste_cursor(monkeypatch, state, events)
    a = _win_adapter(monkeypatch, ctrl)
    app = CodaApp(a)
    assert app.handle("world").kind == "ok"
    assert state["text"] == " WorldLine one\r\nLine two\r\n"
    r = app.handle("scratch that")
    assert r.kind == "ok"
    assert state["text"] == "Line one\r\nLine two\r\n"
    assert ("delete",) in events


def test_rich_caret_at_start_insert_then_undo_removes_the_same_words(monkeypatch):
    from coda_assistive.app import CodaApp
    state = {"text": "Line one\r\n", "sel_start": 0, "sel_end": 0, "clip": "user clip"}
    ctrl = TextBox(state, tname="DocumentControl")
    events = []
    _hook_paste_cursor(monkeypatch, state, events)
    a = _win_adapter(monkeypatch, ctrl)
    app = CodaApp(a)
    assert app.handle("world").kind == "ok"
    assert state["text"] == " WorldLine one\r\n"
    r = app.handle("undo that")
    assert r.kind == "ok" and "undid" in r.message.lower()
    assert state["text"] == "Line one\r\n"
    assert ("delete",) in events

# ============================================================================
# Round 7: clipboard timing, table-safe selection, caret restore, whole field
# ============================================================================

class _VirtualClock:
    def __init__(self):
        self.t = 0.0
        self.pending = []

    def sleep(self, dt):
        self.t += max(0.0, dt)
        due = [p for p in self.pending if p[0] <= self.t]
        self.pending = [p for p in self.pending if p[0] > self.t]
        for _when, fn in due:
            fn()

    def monotonic(self):
        return self.t

    def after(self, delay, fn):
        self.pending.append((self.t + delay, fn))


def _hook_late_paste(monkeypatch, state, events, clock, delay, paste_text=None,
                     typed=None, type_at=0.3):
    """Fake app that only reads the clipboard `delay` seconds after Ctrl+V.

    If `typed` is set, the user presses that key at `type_at` seconds (before the late
    paste when type_at < delay), replacing any selection or inserting at the cursor.
    """
    from coda_assistive.platform import windows

    def cget():
        return state["clip"]

    def cset(t):
        events.append(("set", t))
        state["clip"] = t

    def ctrl_v():
        events.append(("paste",))

        if typed is not None:
            def do_type():
                events.append(("type", typed, state["clip"]))
                txt = state["text"]
                s = state.get("sel_start", len(txt))
                e = state.get("sel_end", s)
                state["text"] = txt[:s] + typed + txt[e:]
                state["sel_start"] = state["sel_end"] = s + len(typed)

            clock.after(type_at, do_type)

        def do_paste():
            word = paste_text if paste_text is not None else state["clip"]
            events.append(("read_clip", word))
            txt = state["text"]
            s = state.get("sel_start", len(txt))
            e = state.get("sel_end", s)
            state["text"] = txt[:s] + word + txt[e:]
            state["sel_start"] = state["sel_end"] = s + len(word)

        clock.after(delay, do_paste)

    def ctrl_delete():
        events.append(("delete",))
        txt = state["text"]
        s = state.get("sel_start", len(txt))
        e = state.get("sel_end", s)
        state["text"] = txt[:s] + txt[e:]
        state["sel_start"] = state["sel_end"] = s

    monkeypatch.setattr(windows, "clipboard_get", cget)
    monkeypatch.setattr(windows, "clipboard_set", cset)
    monkeypatch.setattr(windows, "send_ctrl_a", lambda: events.append(("all",)), raising=False)
    monkeypatch.setattr(windows, "send_ctrl_v", ctrl_v)
    monkeypatch.setattr(windows, "send_delete", ctrl_delete, raising=False)
    monkeypatch.setattr(windows, "clipboard_has_other_formats", lambda: False, raising=False)

def _virtual_time(monkeypatch):
    from coda_assistive.platform import windows
    clock = _VirtualClock()
    monkeypatch.setattr(windows.time, "sleep", clock.sleep)
    monkeypatch.setattr(windows.time, "monotonic", clock.monotonic)
    return clock


@pytest.mark.parametrize("delay", [0.5, 1.0, 3.0])
def test_paste_keeps_clipboard_until_late_app_reads_it(monkeypatch, delay):
    clock = _virtual_time(monkeypatch)
    state = {"text": "Hello", "sel_start": 5, "sel_end": 5, "clip": "CLIPBOARD TEST"}
    events = []
    ctrl = TextBox(state, tname="DocumentControl")
    _hook_late_paste(monkeypatch, state, events, clock, delay)
    a = _win_adapter(monkeypatch, ctrl)
    a.write_field("Hello World")
    assert state["text"] == "Hello World"          # Coda's words, not the old clipboard
    assert ("read_clip", " World") in events       # clipboard still held Coda's words at read time
    assert state["clip"] == "CLIPBOARD TEST"       # restored only after the words arrived


def test_replace_keeps_clipboard_until_late_app_reads_it(monkeypatch):
    clock = _virtual_time(monkeypatch)
    state = {"text": "Hello world", "sel_start": 0, "sel_end": 0, "clip": "CLIPBOARD TEST"}
    events = []
    ctrl = TextBox(state, tname="DocumentControl")
    _hook_late_paste(monkeypatch, state, events, clock, 1.0)
    a = _win_adapter(monkeypatch, ctrl)
    a.write_field("Hello there")
    assert state["text"] == "Hello there"
    assert ("read_clip", "there") in events
    assert state["clip"] == "CLIPBOARD TEST"


def test_late_paste_timeout_leaves_coda_words_on_clipboard(monkeypatch):
    from coda_assistive.platform.base import WriteRefused
    clock = _virtual_time(monkeypatch)
    state = {"text": "Hello", "sel_start": 5, "sel_end": 5, "clip": "CLIPBOARD TEST"}
    events = []
    ctrl = TextBox(state, tname="DocumentControl")
    _hook_late_paste(monkeypatch, state, events, clock, 10.0)
    a = _win_adapter(monkeypatch, ctrl)
    with pytest.raises(WriteRefused) as ei:
        a.write_field("Hello World")
    msg = str(ei.value).lower()
    assert "never appeared" in msg and "left them on the clipboard" in msg
    assert state["text"] == "Hello"
    assert state["clip"] == " World"               # old clipboard NOT put back


def test_wrong_text_arriving_is_reported_with_offer_to_remove(monkeypatch):
    from coda_assistive.platform.base import WrongTextArrived
    clock = _virtual_time(monkeypatch)
    state = {"text": "Hello", "sel_start": 5, "sel_end": 5, "clip": "CLIPBOARD TEST"}
    events = []
    ctrl = TextBox(state, tname="DocumentControl")
    _hook_late_paste(monkeypatch, state, events, clock, 0.5, paste_text="CLIPBOARD TEST")
    a = _win_adapter(monkeypatch, ctrl)
    with pytest.raises(WrongTextArrived) as ei:
        a.write_field("Hello World")
    msg = str(ei.value).lower()
    assert "wrong text" in msg and "scratch that" in msg and "remove" in msg
    assert "from the clipboard" in msg
    assert state["text"] == "HelloCLIPBOARD TEST"
    assert a.last_wrong_range == (5, 5 + len("CLIPBOARD TEST"))
    assert state["clip"] == "CLIPBOARD TEST"


def test_refusal_leaves_the_cursor_where_it_was_and_nothing_selected(monkeypatch):
    from coda_assistive.platform.base import WriteRefused
    clock = _virtual_time(monkeypatch)
    state = {"text": "Line one\r\nLine two\r\n", "sel_start": 2, "sel_end": 2, "clip": "CLIPBOARD TEST"}
    events = []
    ctrl = TextBox(state, tname="DocumentControl")

    def cset(t):
        events.append(("set", t))
        state["clip"] = t
        if t == "three":
            state["clip"] = "other app text"

    from coda_assistive.platform import windows
    _hook_late_paste(monkeypatch, state, events, clock, 0.5)
    monkeypatch.setattr(windows, "clipboard_set", cset)
    a = _win_adapter(monkeypatch, ctrl)
    with pytest.raises(WriteRefused):
        a.write_field("Line one\r\nLine three\r\n")
    info = a._selection_info(ctrl)
    assert info == ("", 2, 2)                       # cursor back, nothing selected
    assert state["text"] == "Line one\r\nLine two\r\n"


def test_selected_text_refusal_leaves_nothing_selected(monkeypatch):
    from coda_assistive.platform.base import WriteRefused
    state = {"text": "Keep this text", "sel_start": 0, "sel_end": 4, "clip": "x"}
    ctrl = TextBox(state, tname="DocumentControl")
    events = []
    _hook_paste_cursor(monkeypatch, state, events)
    a = _win_adapter(monkeypatch, ctrl)
    with pytest.raises(WriteRefused):
        a.write_field("Keep this text plus")
    assert state["sel_start"] == state["sel_end"]
    info = a._selection_info(ctrl)
    assert info is not None and info[0] == ""


def test_timeout_during_replace_leaves_nothing_selected(monkeypatch):
    from coda_assistive.platform.base import WriteRefused
    clock = _virtual_time(monkeypatch)
    state = {"text": "Line one\r\nLine two\r\n", "sel_start": 2, "sel_end": 2, "clip": "CLIPBOARD TEST"}
    events = []
    ctrl = TextBox(state, tname="DocumentControl")
    _hook_late_paste(monkeypatch, state, events, clock, 10.0)
    a = _win_adapter(monkeypatch, ctrl)
    with pytest.raises(WriteRefused):
        a.write_field("Line one\r\nLine three\r\n")
    info = a._selection_info(ctrl)
    assert info == ("", 2, 2)
    assert state["text"] == "Line one\r\nLine two\r\n"


def test_table_marks_do_not_break_rich_correction(monkeypatch):
    from coda_assistive.app import CodaApp

    state = {"text": "Item\x07Qty\x07\x07Widgets\x074\x07\x07\rSecond line\r",
             "sel_start": 0, "sel_end": 0, "clip": "CLIPBOARD TEST"}

    class SkewedRange(FakeRange):
        def Clone(self):
            return SkewedRange(self.state, self.start, self.end)

        def MoveEndpointByUnit(self, end_point, unit, count):
            adj = count + (1 if count > 0 else (-1 if count < 0 else 0))
            return FakeRange.MoveEndpointByUnit(self, end_point, unit, adj)

    class SkewedTextPattern(FakeTextPattern):
        def __init__(self, state):
            super().__init__(state)
            self.DocumentRange = SkewedRange(self.state, 0, len(self.state["text"]))

    class SkewedBox(TextBox):
        def GetTextPattern(self):
            return SkewedTextPattern(self.state)

    ctrl = SkewedBox(state, tname="DocumentControl")
    events = []
    _hook_paste_cursor(monkeypatch, state, events)
    a = _win_adapter(monkeypatch, ctrl)
    app = CodaApp(a)
    r = app.handle("change second to third")
    assert r.kind == "ok"
    assert state["text"] == "Item\x07Qty\x07\x07Widgets\x074\x07\x07\rThird line\r"
    assert [e[1] for e in events if e[0] == "paste"] == ["Third"]


def test_whole_field_change_when_coda_inserted_the_words(monkeypatch):
    from coda_assistive.app import CodaApp
    state = {"text": "", "sel_start": 0, "sel_end": 0, "clip": "CLIPBOARD TEST"}
    ctrl = TextBox(state, tname="DocumentControl")
    events = []
    _hook_paste_cursor(monkeypatch, state, events)
    a = _win_adapter(monkeypatch, ctrl)
    app = CodaApp(a)
    assert app.handle("hello").kind == "ok"
    assert state["text"] == "Hello"
    r = app.handle("change hello to goodbye")
    assert r.kind == "ok"
    assert state["text"] == "Goodbye"
    r2 = app.handle("undo that")
    assert r2.kind == "ok"
    assert state["text"] == "Hello"


def test_whole_field_change_refused_when_the_text_was_not_codas(monkeypatch):
    from coda_assistive.app import CodaApp
    state = {"text": "Hello", "sel_start": 0, "sel_end": 0, "clip": "CLIPBOARD TEST"}
    ctrl = TextBox(state, tname="DocumentControl")
    events = []
    _hook_paste_cursor(monkeypatch, state, events)
    a = _win_adapter(monkeypatch, ctrl)
    app = CodaApp(a)
    r = app.handle("change hello to goodbye")
    assert r.kind == "error"
    assert "whole" in r.message.lower() or "replace" in r.message.lower()
    assert state["text"] == "Hello"
    assert [e for e in events if e[0] == "paste"] == []

def test_rich_field_read_uses_value_when_textpattern_adds_only_a_trailing_paragraph_mark(monkeypatch):
    # Chrome's textarea TextPattern reports one extra "\n" at the end that is not in the
    # real value; the ValuePattern value is the real text.
    class TrailTP(FakeTextPattern):
        pass

    class TrailVP:
        Value = "hello\n"
        IsReadOnly = False

    class TrailBox(FakeControl):
        ClassName = ""
        ControlTypeName = "EditControl"
        IsPassword = False

        def GetValuePattern(self):
            return TrailVP()

        def GetTextPattern(self):
            return TrailTP("hello\n\n")

    a = _win_adapter(monkeypatch, TrailBox())
    ctrl = TrailBox()
    assert a._is_rich_field(ctrl)
    assert a._read_value(ctrl) == "hello\n"

# ============================================================================
# Round 8: a field change is not proof the app read the clipboard
# ============================================================================

@pytest.mark.parametrize("delay", [1.0, 3.0])
def test_keypress_during_late_paste_keeps_both_and_follows_real_text_insert(monkeypatch, delay):
    from coda_assistive.app import CodaApp
    clock = _virtual_time(monkeypatch)
    state = {"text": "Hello", "sel_start": 5, "sel_end": 5, "clip": "CLIPBOARD TEST"}
    events = []
    ctrl = TextBox(state, tname="DocumentControl")
    _hook_late_paste(monkeypatch, state, events, clock, delay, typed="!", type_at=0.3)
    a = _win_adapter(monkeypatch, ctrl)
    app = CodaApp(a)
    r = app.handle("world")
    assert r.kind == "ok", r.message
    assert state["text"] == "Hello! World"                  # typed key and Coda's words both kept
    assert app.doc.text == "Hello! World"                   # Coda follows the real field text
    assert state["clip"] == "CLIPBOARD TEST"
    typ = next(e for e in events if e[0] == "type")
    assert typ[2] == " World"                               # clipboard still held Coda's words on keypress
    i_read = next(i for i, e in enumerate(events) if e[0] == "read_clip")
    i_restore = next(i for i, e in enumerate(events)
                     if e[0] == "set" and e[1] == "CLIPBOARD TEST")
    assert i_read < i_restore                               # restored only after the paste really arrived
    r2 = app.handle("scratch that")
    assert r2.kind == "ok", r2.message
    assert state["text"] == "Hello!"                        # only Coda's words removed, typed key kept
    assert state["clip"] == "CLIPBOARD TEST"


@pytest.mark.parametrize("delay", [1.0, 3.0])
def test_keypress_during_late_paste_keeps_both_and_follows_real_text_replace(monkeypatch, delay):
    from coda_assistive.app import CodaApp
    clock = _virtual_time(monkeypatch)
    state = {"text": "Hello world", "sel_start": 0, "sel_end": 0, "clip": "CLIPBOARD TEST"}
    events = []
    ctrl = TextBox(state, tname="DocumentControl")
    _hook_late_paste(monkeypatch, state, events, clock, delay, typed="!", type_at=0.3)
    a = _win_adapter(monkeypatch, ctrl)
    app = CodaApp(a)
    r = app.handle("change world to there")
    assert r.kind == "ok", r.message
    assert state["text"] == "Hello !there"                  # typed key replaced the selection, Coda's word arrived after it
    assert app.doc.text == "Hello !there"
    assert state["clip"] == "CLIPBOARD TEST"
    assert any(sp.start == 7 and sp.end == 12 for sp in app.doc.spans)   # tracked at its real place
    i_read = next(i for i, e in enumerate(events) if e[0] == "read_clip")
    i_restore = next(i for i, e in enumerate(events)
                     if e[0] == "set" and e[1] == "CLIPBOARD TEST")
    assert i_read < i_restore


def test_keypress_alone_keeps_waiting_then_leaves_words_on_clipboard_without_scratch_offer(monkeypatch):
    from coda_assistive.platform.base import WriteRefused
    clock = _virtual_time(monkeypatch)
    state = {"text": "Hello", "sel_start": 5, "sel_end": 5, "clip": "CLIPBOARD TEST"}
    events = []
    ctrl = TextBox(state, tname="DocumentControl")
    _hook_late_paste(monkeypatch, state, events, clock, 10.0, typed="!", type_at=0.3)
    a = _win_adapter(monkeypatch, ctrl)
    with pytest.raises(WriteRefused) as ei:
        a.write_field("Hello World")
    msg = str(ei.value).lower()
    assert "never appeared" in msg and "left them on the clipboard" in msg
    assert "scratch that" not in msg and "wrong text" not in msg
    assert state["text"] == "Hello!"
    assert state["clip"] == " World"                        # Coda's words left in case of a late paste
    assert a.last_wrong_range is None                       # typed text is never offered for removal
    assert ("set", "CLIPBOARD TEST") not in events


def test_keypress_then_old_clipboard_text_offers_scratch_only_for_clipboard_text(monkeypatch):
    from coda_assistive.app import CodaApp
    clock = _virtual_time(monkeypatch)
    state = {"text": "Hello", "sel_start": 5, "sel_end": 5, "clip": "CLIPBOARD TEST"}
    events = []
    ctrl = TextBox(state, tname="DocumentControl")
    _hook_late_paste(monkeypatch, state, events, clock, 1.0, typed="!", type_at=0.3,
                     paste_text="CLIPBOARD TEST")
    a = _win_adapter(monkeypatch, ctrl)
    app = CodaApp(a)
    r = app.handle("world")
    assert r.kind == "error"
    low = r.message.lower()
    assert "wrong text" in low and "scratch that" in low and "from the clipboard" in low
    assert state["text"] == "Hello!CLIPBOARD TEST"
    assert state["clip"] == "CLIPBOARD TEST"
    r2 = app.handle("scratch that")
    assert r2.kind == "ok", r2.message
    assert state["text"] == "Hello!"                        # only the clipboard text removed
    assert state["clip"] == "CLIPBOARD TEST"


def test_wrong_clipboard_text_replacing_a_selection_does_not_offer_scratch(monkeypatch):
    from coda_assistive.platform.base import WrongTextArrived
    clock = _virtual_time(monkeypatch)
    state = {"text": "Hello world", "sel_start": 0, "sel_end": 0, "clip": "CLIPBOARD TEST"}
    events = []
    ctrl = TextBox(state, tname="DocumentControl")
    _hook_late_paste(monkeypatch, state, events, clock, 1.0, paste_text="CLIPBOARD TEST")
    a = _win_adapter(monkeypatch, ctrl)
    with pytest.raises(WrongTextArrived) as ei:
        a.write_field("Hello there")
    low = str(ei.value).lower()
    assert "wrong text" in low and "from the clipboard" in low
    assert "scratch that" not in low and "ctrl+z" in low
    assert a.last_wrong_range is None
    assert state["clip"] == "CLIPBOARD TEST"
