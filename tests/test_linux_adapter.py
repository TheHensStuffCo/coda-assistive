# SPDX-License-Identifier: AGPL-3.0-only
"""Linux adapter logic exercised on any OS with a fake Atspi backend."""
from coda_assistive.platform.base import verb_for_name
from coda_assistive.platform.linux import LinuxAdapter, is_password_role


class StateType:
    FOCUSED = "focused"
    EDITABLE = "editable"
    ACTIVE = "active"


class StateSet:
    def __init__(self, states):
        self.states = set(states)

    def contains(self, st):
        return st in self.states


class Node:
    def __init__(self, role, name="", text=None, focused=False, editable=False,
                 actions=None, children=None, active=False, bus_name="", path=""):
        self.role = role
        self.name = name
        self.text = text
        self.focused = focused
        self.editable = editable
        self.active = active
        self.bus_name = bus_name
        self.path = path
        self.actions = list(actions or [])
        self.children = list(children or [])
        self.parent = None
        self.grabbed = False
        self.acted = []
        for c in self.children:
            c.parent = self

    def get_bus_name(self):
        return self.bus_name

    def get_role_name(self):
        return self.role

    def get_name(self):
        return self.name

    def get_child_count(self):
        return len(self.children)

    def get_child_at_index(self, i):
        return self.children[i]

    def get_parent(self):
        return self.parent

    def get_state_set(self):
        s = set()
        if self.focused:
            s.add(StateType.FOCUSED)
        if self.editable:
            s.add(StateType.EDITABLE)
        if self.active:
            s.add(StateType.ACTIVE)
        return StateSet(s)


class Text:
    @staticmethod
    def get_character_count(n):
        return len(n.text or "")

    @staticmethod
    def get_text(n, a, b):
        t = n.text or ""
        return t if b < 0 else t[a:b]


class EditableText:
    @staticmethod
    def set_text_contents(n, text):
        n.text = text
        return True


class Action:
    @staticmethod
    def get_n_actions(n):
        return len(n.actions)

    @staticmethod
    def do_action(n, i):
        n.acted.append(n.actions[i])
        return True


class Component:
    @staticmethod
    def grab_focus(n):
        n.grabbed = True
        return True


class FakeAtspi:
    StateType = StateType
    Text = Text
    EditableText = EditableText
    Action = Action
    Component = Component

    def __init__(self, root):
        self.root = root

    def get_desktop(self, i):
        return self.root


def make_tree():
    body = Node("entry", "Body", text="hello world", focused=True, editable=True, actions=["activate"])
    subject = Node("entry", "Subject", text="", editable=True)
    send = Node("push button", "Send", actions=["click"])
    save = Node("push button", "Save draft", actions=["click"])
    link = Node("link", "Edit in browser", actions=["jump"])
    pw = Node("password text", "Password", text="hunter2", editable=True)
    frame = Node("frame", "Compose", active=True, children=[subject, body, send, save, link, pw])
    ignore = Node("push button", "Ignore me", actions=["click"])
    other = Node("frame", "Other window", children=[ignore])
    app = Node("application", "Mail", children=[frame, other])
    desktop = Node("desktop frame", "Desktop", children=[app])
    return desktop, {"body": body, "subject": subject, "send": send, "save": save,
                     "link": link, "pw": pw, "ignore": ignore}


def adapter():
    desktop, nodes = make_tree()
    return LinuxAdapter(atspi=FakeAtspi(desktop)), nodes


def test_availability():
    assert adapter()[0].available is True
    assert LinuxAdapter(load=False).available is False


def test_read_focused_text():
    a, _ = adapter()
    assert a.read_field_text() == "hello world"


def test_write_focused_text():
    a, n = adapter()
    a.write_field("new text")
    assert n["body"].text == "new text"


def test_password_field_is_invisible():
    import pytest
    from coda_assistive.platform.base import WriteRefused
    desktop, n = make_tree()
    n["body"].focused = False
    n["pw"].focused = True
    a = LinuxAdapter(atspi=FakeAtspi(desktop))
    assert a.read_field_text() == ""
    with pytest.raises(WriteRefused):
        a.write_field("should not land")
    assert n["pw"].text == "hunter2"
    assert is_password_role("password text") and not is_password_role("entry")


def test_list_controls_scoped_to_active_frame():
    a, _ = adapter()
    names = [c.name for c in a.list_controls()]
    assert "Send" in names and "Save draft" in names and "Ignore me" not in names
    send = next(c for c in a.list_controls() if c.name == "Send")
    assert send.verb == "send"
    save = next(c for c in a.list_controls() if c.name == "Save draft")
    assert save.verb is None


def test_invoke_control_uses_action_interface():
    a, n = adapter()
    send = next(c for c in a.list_controls() if c.name == "Send")
    assert a.invoke_control(send) == 'Clicked "Send"'
    assert n["send"].acted == ["click"]


def test_focus_field_skips_password():
    a, n = adapter()
    assert a.focus_field("subject") is True
    assert n["subject"].grabbed
    assert a.focus_field("password") is False
    assert not n["pw"].grabbed


def test_no_focus_no_crash():
    a = LinuxAdapter(atspi=FakeAtspi(Node("desktop frame", "Desktop")))
    assert a.read_field_text() == ""
    assert a.list_controls() == []
    assert a.focus_field("x") is False


def test_verb_for_name():
    assert verb_for_name("Send") == "send"
    assert verb_for_name("Delete draft") == "delete"
    assert verb_for_name("Save draft") is None


def test_invoke_control_cancels_when_name_or_window_changed():
    import pytest
    from coda_assistive.platform.base import ActionFailed

    a, n = adapter()
    send = next(c for c in a.list_controls() if c.name == "Send")
    assert send.window == "Compose"
    n["send"].name = "Discard"
    with pytest.raises(ActionFailed) as ei:
        a.invoke_control(send)
    assert "cancel" in str(ei.value).lower()
    assert n["send"].acted == []
    n["send"].name = "Send"
    frame = n["send"].parent
    frame.name = "Other window"
    with pytest.raises(ActionFailed) as ei:
        a.invoke_control(send)
    assert "cancel" in str(ei.value).lower()
    assert n["send"].acted == []


def test_field_key_changes_when_focus_moves():
    a, n = adapter()
    first = a.field_key()
    assert first
    n["body"].focused = False
    n["subject"].focused = True
    assert a.field_key() != first


def test_focused_ignores_shell_chrome():
    desk, _ = make_tree()
    shell_app = Node("application", "gnome-shell", children=[Node("window", "Main stage", focused=True)])
    shell_app.parent = desk
    desk.children.insert(0, shell_app)
    a = LinuxAdapter(atspi=FakeAtspi(desk))
    f = a._focused()
    assert f is not None and a._role(f) == "entry" and a._name(f) == "Body"

def test_read_field_separates_empty_from_unreadable():
    import pytest
    from coda_assistive.platform.base import FieldUnreadable

    # password field -> unreadable
    desktop, n = make_tree()
    n["body"].focused = False
    n["pw"].focused = True
    a = LinuxAdapter(atspi=FakeAtspi(desktop))
    with pytest.raises(FieldUnreadable):
        a.read_field()

    # nothing focused -> unreadable
    desktop, n = make_tree()
    n["body"].focused = False
    a = LinuxAdapter(atspi=FakeAtspi(desktop))
    with pytest.raises(FieldUnreadable):
        a.read_field()

    # readable, empty -> empty string
    desktop, n = make_tree()
    n["body"].text = ""
    a = LinuxAdapter(atspi=FakeAtspi(desktop))
    assert a.read_field() == ""

# ============================================================================
# Linux round 3: write confirmation, active window, field identity, editable
# state, failed clicks, numbered duplicate buttons
# ============================================================================

def _adapter_with_editable(editable_cls):
    desktop, n = make_tree()

    class A(FakeAtspi):
        EditableText = editable_cls

    return LinuxAdapter(atspi=A(desktop)), n


def test_write_field_refuses_when_set_text_contents_returns_false():
    import pytest
    from coda_assistive.platform.base import WriteRefused

    class Reject:
        @staticmethod
        def set_text_contents(n, text):
            return False

    a, n = _adapter_with_editable(Reject)
    with pytest.raises(WriteRefused):
        a.write_field("new text")
    assert n["body"].text == "hello world"


def test_write_field_refuses_when_set_text_contents_raises():
    import pytest
    from coda_assistive.platform.base import WriteRefused

    class Boom:
        @staticmethod
        def set_text_contents(n, text):
            raise RuntimeError("boom")

    a, n = _adapter_with_editable(Boom)
    with pytest.raises(WriteRefused):
        a.write_field("new text")
    assert n["body"].text == "hello world"


def test_write_field_refuses_when_readback_does_not_match():
    import pytest
    from coda_assistive.platform.base import WriteRefused

    class Silent:
        @staticmethod
        def set_text_contents(n, text):
            return True          # claims success, changes nothing

    a, n = _adapter_with_editable(Silent)
    with pytest.raises(WriteRefused):
        a.write_field("new text")
    assert n["body"].text == "hello world"


def test_focused_refuses_when_no_window_is_active():
    import pytest
    from coda_assistive.platform.base import FieldUnreadable

    desktop, n = make_tree()
    n["body"].parent.active = False
    a = LinuxAdapter(atspi=FakeAtspi(desktop))
    assert a._focused() is None
    with pytest.raises(FieldUnreadable):
        a.read_field()


def test_focused_refuses_when_two_windows_claim_to_be_active():
    desktop, n = make_tree()
    n["ignore"].parent.active = True
    a = LinuxAdapter(atspi=FakeAtspi(desktop))
    assert a._focused() is None


def test_focused_ignores_focus_inside_an_inactive_window():
    desktop, n = make_tree()
    n["body"].focused = False
    n["ignore"].focused = True      # a FOCUSED node in the inactive "Other window"
    a = LinuxAdapter(atspi=FakeAtspi(desktop))
    assert a._focused() is None


def test_field_key_uses_bus_name_and_object_path_for_unnamed_fields():
    desktop, n = make_tree()
    compose = n["body"].parent
    f1 = Node("entry", "", text="first", focused=True, editable=True,
              bus_name=":1.7", path="/org/a11y/atspi/accessible/11")
    f2 = Node("entry", "", text="second", editable=True,
              bus_name=":1.7", path="/org/a11y/atspi/accessible/12")
    compose.children.extend([f1, f2])
    f1.parent = compose
    f2.parent = compose
    n["body"].focused = False
    a = LinuxAdapter(atspi=FakeAtspi(desktop))
    k1 = a.field_key()
    assert ":1.7" in k1 and "/org/a11y/atspi/accessible/11" in k1
    f1.focused = False
    f2.focused = True
    k2 = a.field_key()
    assert k2 != k1 and "/org/a11y/atspi/accessible/12" in k2


def test_read_only_text_box_is_refused_for_writing():
    import pytest
    from coda_assistive.platform.base import WriteRefused

    desktop, n = make_tree()
    compose = n["body"].parent
    ro = Node("entry", "Read only", text="locked", focused=True, editable=False)
    compose.children.append(ro)
    ro.parent = compose
    n["body"].focused = False
    a = LinuxAdapter(atspi=FakeAtspi(desktop))
    assert a._is_editable(ro) is False
    with pytest.raises(WriteRefused):
        a.write_field("new")
    assert ro.text == "locked"
    assert a.focus_field("read only") is False and not ro.grabbed


def test_failed_click_is_reported_as_error_and_not_recorded():
    from coda_assistive.app import CodaApp

    a, n = adapter()
    n["save"].actions = []          # nothing to act on -> the click cannot happen
    app = CodaApp(a)
    r = app.handle("click save draft")
    assert r.kind == "error"
    assert "save draft" in r.message.lower()
    assert app.history.actions() == []
    assert n["save"].acted == []


def test_invoke_control_raises_action_failed_when_do_action_returns_false():
    import pytest
    from coda_assistive.app import CodaApp
    from coda_assistive.platform.base import ActionFailed

    class RefusingAction(Action):
        @staticmethod
        def do_action(n, i):
            return False

    desktop, n = make_tree()

    class A(FakeAtspi):
        Action = RefusingAction

    a = LinuxAdapter(atspi=A(desktop))
    save = next(c for c in a.list_controls() if c.name == "Save draft")
    with pytest.raises(ActionFailed):
        a.invoke_control(save)

    app = CodaApp(a)
    r = app.handle("click save draft")
    assert r.kind == "error" and app.history.actions() == []


def test_invoke_control_raises_action_failed_when_name_changed():
    import pytest
    from coda_assistive.platform.base import ActionFailed

    a, n = adapter()
    send = next(c for c in a.list_controls() if c.name == "Send")
    n["send"].name = "Discard"
    with pytest.raises(ActionFailed):
        a.invoke_control(send)
    assert n["send"].acted == []


def test_same_named_buttons_in_one_window_are_numbered():
    import pytest
    from coda_assistive.platform.base import AmbiguousControl

    desktop, n = make_tree()
    compose = n["body"].parent
    d1 = Node("push button", "Delete", actions=["click"])
    d2 = Node("push button", "Delete", actions=["click"])
    compose.children.extend([d1, d2])
    d1.parent = compose
    d2.parent = compose
    a = LinuxAdapter(atspi=FakeAtspi(desktop))
    ctrls = [c for c in a.list_controls() if c.name.lower().startswith("delete")]
    assert [c.name for c in ctrls] == ["Delete 1", "Delete 2"]
    with pytest.raises(AmbiguousControl):
        a.find_control("delete")
    c2 = a.find_control("delete 2")
    assert "clicked" in a.invoke_control(c2).lower()
    assert d2.acted == ["click"] and d1.acted == []


def test_same_named_buttons_across_windows_are_not_numbered_by_the_helper():
    from coda_assistive.platform.base import Control, number_duplicate_names
    cs = [Control("a", "Delete", window="Compose"), Control("b", "Delete", window="Trash")]
    number_duplicate_names(cs)
    assert [c.name for c in cs] == ["Delete", "Delete"]

# ============================================================================
# Linux round 4: read-back confirmation tolerances, identity through position
# shifts
# ============================================================================

def test_linux_write_field_tolerates_trailing_line_break_added_by_app():
    class AddsBreak(EditableText):
        @staticmethod
        def set_text_contents(n, text):
            n.text = text + "\r\n"
            return True

    a, n = _adapter_with_editable(AddsBreak)
    a.write_field("Hello world")
    assert n["body"].text == "Hello world\r\n"


def test_linux_write_field_failure_after_change_does_not_say_nothing_written():
    import pytest
    from coda_assistive.platform.base import WriteRefused

    class Garbles(EditableText):
        @staticmethod
        def set_text_contents(n, text):
            n.text = text[:4]
            return True

    a, n = _adapter_with_editable(Garbles)
    with pytest.raises(WriteRefused) as ei:
        a.write_field("Hello world")
    assert "nothing was written" not in str(ei.value).lower()


def test_linux_controls_carry_identity_and_invoke_follows_it():
    desktop, n = make_tree()
    compose = n["body"].parent
    d1 = Node("push button", "Delete", actions=["click"], path="/org/a11y/atspi/accessible/31")
    d2 = Node("push button", "Delete", actions=["click"], path="/org/a11y/atspi/accessible/32")
    compose.children.extend([d1, d2])
    d1.parent = compose
    d2.parent = compose
    a = LinuxAdapter(atspi=FakeAtspi(desktop))
    dels = [c for c in a.list_controls() if c.name.startswith("Delete")]
    assert [c.name for c in dels] == ["Delete 1", "Delete 2"]
    assert dels[0].identity and dels[1].identity and dels[0].identity != dels[1].identity
    assert "32" in dels[1].identity

    x = Node("push button", "Archive", actions=["click"], path="/org/a11y/atspi/accessible/30")
    compose.children.insert(compose.children.index(d1), x)
    x.parent = compose
    a.list_controls()                 # rebuild maps: every positional id shifted
    r = a.invoke_control(dels[1])
    assert "clicked" in r.lower()
    assert d2.acted == ["click"] and d1.acted == [] and x.acted == []


# ============================================================================
# Linux round 6: rich editors (role 'text') are insert-only or refused
# ============================================================================

def test_linux_rich_editor_never_replaces_the_whole_text():
    import pytest
    from coda_assistive.platform.base import WriteRefused

    calls = []

    class InsertEditable(EditableText):
        @staticmethod
        def set_text_contents(n, text):
            calls.append(("set", text))
            n.text = text
            return True

        @staticmethod
        def insert_text(n, position, text, length):
            calls.append(("insert", position, text))
            n.text = n.text[:position] + text + n.text[position:]
            return True

    desktop, n = make_tree()
    n["body"].role = "text"        # multi-line / rich editor (e.g. Thunderbird message body)

    class A(FakeAtspi):
        EditableText = InsertEditable

    a = LinuxAdapter(atspi=A(desktop))
    with pytest.raises(WriteRefused) as ei:
        a.write_field("a completely different body")
    assert "rich editor" in str(ei.value).lower()
    assert n["body"].text == "hello world"
    assert [c for c in calls if c[0] == "set"] == []

    # adding new words at the end only is allowed, via insert_text
    a.write_field("hello world and more")
    assert n["body"].text == "hello world and more"
    assert ("insert", 11, " and more") in calls
    assert [c for c in calls if c[0] == "set"] == []


def test_linux_rich_editor_refuses_when_insert_is_not_available():
    import pytest
    from coda_assistive.platform.base import WriteRefused

    class NoInsert(EditableText):
        @staticmethod
        def set_text_contents(n, text):
            raise AssertionError("set_text_contents must not be called on a rich editor")

    desktop, n = make_tree()
    n["body"].role = "text"

    class A(FakeAtspi):
        EditableText = NoInsert

    a = LinuxAdapter(atspi=A(desktop))
    with pytest.raises(WriteRefused):
        a.write_field("hello world and more")
    assert n["body"].text == "hello world"
    with pytest.raises(WriteRefused):
        a.write_field("different")
    assert n["body"].text == "hello world"


def test_linux_entry_is_still_plain_and_may_be_replaced():
    a, n = _adapter_with_editable(EditableText)
    a.write_field("replaced whole text")
    assert n["body"].text == "replaced whole text"
