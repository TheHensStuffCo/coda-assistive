# SPDX-License-Identifier: AGPL-3.0-only
import pytest

from coda_assistive.app import CodaApp
from coda_assistive.core.journal import Journal, NullProtector
from coda_assistive.platform.base import Control
from coda_assistive.platform.sim import SimAdapter


class Clock:
    def __init__(self):
        self.t = 0.0

    def __call__(self):
        return self.t


@pytest.fixture
def app():
    return CodaApp(SimAdapter())


FIRST = ("dear doctor patel comma i need to reschedule my follow up appointment "
         "from there office to next tuesday period")


def test_golden_path(app):
    r = app.handle(FIRST, ["there"])
    assert r.kind == "ok"
    assert app.doc.text == ("Dear doctor patel, I need to reschedule my follow up "
                            "appointment from there office to next tuesday.")
    assert len(app.doc.open_spans()) == 1
    s, e = app.doc.uncertain[0]
    assert app.doc.text[s:e] == "there"

    r = app.handle("make that their")
    assert 'changed "there" to "their"' in r.message.lower()
    assert "from their office" in app.doc.text
    assert app.doc.open_spans() == []
    assert app.corrections == [("there", "their")]

    r = app.handle("change next tuesday to monday")
    assert 'changed "next tuesday" to "monday"' in r.message.lower()
    assert app.doc.text.endswith("to monday.")

    r = app.handle("read that back")
    assert app.adapter.log[-1].startswith("speak:")
    assert r.speak == app.doc.text

    g = app.handle("click send")
    assert g.kind == "gate" and 'Say "send it" or "hold"' in g.message
    assert app.adapter.sent == []

    assert app.handle("hold").kind == "ok"
    assert app.adapter.sent == []

    assert app.handle("click send").kind == "gate"
    r = app.handle("send it")
    assert "Will send in 8 seconds" in r.message
    assert app.adapter.sent == []          # held, not sent yet

    r = app.handle("undo the send")
    assert r.message == "Pulled back. Nothing was sent."
    assert app.adapter.sent == []


def test_gate_confirmation_verb_must_match():
    app = CodaApp(SimAdapter())
    g = app.handle("click discard")
    assert g.kind == "gate" and '"delete it"' in g.message
    r = app.handle("send it")          # wrong verb: cancels the gate, deletes nothing
    assert r.kind == "error"
    assert app.policy.gate() is None
    assert app.handle("delete it").message == "Nothing is waiting for confirmation."


def test_gate_expires_after_8_seconds():
    clock = Clock()
    app = CodaApp(SimAdapter(), clock=clock)
    assert app.handle("click send").kind == "gate"
    clock.t = 8.0
    r = app.handle("confirm send")
    assert r.message == "Nothing is waiting for confirmation."
    assert app.adapter.sent == []


def test_other_speech_cancels_gate_and_is_still_dictated():
    app = CodaApp(SimAdapter())
    assert app.handle("click send").kind == "gate"
    r = app.handle("hello world")
    assert r.kind == "ok" and app.doc.text == "Hello world"
    assert app.policy.gate() is None
    assert app.handle("send it").message == "Nothing is waiting for confirmation."
    assert app.adapter.sent == []


def test_undo_and_redo():
    app = CodaApp(SimAdapter())
    app.handle("hello world")
    app.handle("second sentence period")
    assert app.doc.text == "Hello world Second sentence."
    assert app.handle("undo that").message.startswith("Undid:")
    assert app.doc.text == "Hello world"
    assert app.handle("redo").message.startswith("Redid:")
    assert app.doc.text == "Hello world Second sentence."


def test_select_transform_and_undo():
    app = CodaApp(SimAdapter("one thing. two things."))
    r = app.handle("select the paragraph about things")
    assert r.kind == "ok" and app.selection is not None and app.selection.text == "one thing. two things."
    r = app.handle("turn that into bullets")
    assert r.message.startswith("Bullets:")
    assert app.doc.text == "- one thing.\n- two things."
    app.handle("undo that")
    assert app.doc.text == "one thing. two things."


def test_rewrite_ops_work_offline():
    app = CodaApp(SimAdapter("This is really just fine. Send me the invoice."))
    app.handle("select the sentence about invoice")
    r = app.handle("make it more polite")
    assert r.kind == "ok"
    assert app.doc.text == "This is really just fine. Could you please send me the invoice."
    app.handle("undo that")
    assert app.doc.text == "This is really just fine. Send me the invoice."
    app.handle("select the sentence about fine")
    r = app.handle("shorten that")
    assert r.kind == "ok"
    assert app.doc.text == "This is fine. Send me the invoice."

def test_scratch_and_say_again():
    app = CodaApp(SimAdapter())
    app.handle("hello world")
    assert app.handle("say that again").kind == "resay"
    assert app.doc.text == ""
    app.handle("hello world")
    r = app.handle("scratch that")
    assert r.message.startswith("Scratched") and app.doc.text == ""


def test_unsettle_and_settle():
    app = CodaApp(SimAdapter())
    app.handle("hello world")
    app.handle("keep that")
    assert app.doc.open_spans() == []
    r = app.handle("unsettle that")
    assert r.message.startswith("Reopened")
    assert len(app.doc.open_spans()) == 1


def test_make_that_without_open_span_is_an_error():
    app = CodaApp(SimAdapter())
    assert app.handle("make that their").kind == "error"


def test_unknown_control_and_field():
    app = CodaApp(SimAdapter())
    assert app.handle("click nonexistent").kind == "error"
    assert app.handle("go to the billing field").kind == "error"


def test_focus_field():
    app = CodaApp(SimAdapter())
    r = app.handle("go to the subject field")
    assert r.message == "Focused the subject field."
    assert app.adapter.focused == "Subject"


def test_undo_named_unknown():
    app = CodaApp(SimAdapter())
    assert app.handle("undo the send").kind == "error"


def test_confirmed_send_fires_after_eight_seconds():
    clock = Clock()
    app = CodaApp(SimAdapter(), clock=clock)
    app.handle("click send")
    r = app.handle("send it")
    assert "Will send in 8 seconds" in r.message
    clock.t = 7.9
    assert app.tick() == []
    assert app.adapter.sent == []
    clock.t = 8.0
    msgs = app.tick()
    assert len(msgs) == 1 and "Sent to" in msgs[0].message
    assert len(app.adapter.sent) == 1
    r = app.handle("undo the send")        # after it really fired, undo still reverts
    assert r.message.startswith("Undid:")
    assert app.adapter.sent == []


def test_hold_and_undo_cancel_a_held_send():
    clock = Clock()
    app = CodaApp(SimAdapter(), clock=clock)
    app.handle("click send")
    app.handle("send it")
    assert app.handle("hold").message == "Pulled back. Nothing was sent."
    clock.t = 100.0
    assert app.tick() == [] and app.adapter.sent == []

    app.handle("click send")
    app.handle("send it")
    assert app.handle("undo that").message == "Pulled back. Nothing was sent."
    assert app.tick(1000.0) == [] and app.adapter.sent == []


def test_journal_records_actions_and_corrections(tmp_path):
    j = Journal(path=tmp_path / "j.bin", protector=NullProtector())
    app = CodaApp(SimAdapter(), journal=j)
    app.handle(FIRST, ["there"])
    app.handle("make that their")
    kinds = [e["kind"] for e in j.entries()]
    assert "action" in kinds and "correction" in kinds
    assert any("there -> their" in e["text"] for e in j.entries() if e["kind"] == "correction")


# --- 1. the field that was read must be the field that is written -----------------

class TwoFieldAdapter(SimAdapter):
    """Two text fields with their own content; focus can move between them."""

    def __init__(self, subject: str = "Subject line", body: str = "Old body"):
        super().__init__("")
        self.texts = {"Subject": subject, "Body": body}
        self.focus = "Subject"
        self.writes: list[tuple[str, str]] = []

    def field_key(self) -> str:
        return self.focus

    def read_field(self) -> str:
        return self.texts[self.focus]

    def read_field_text(self) -> str:
        return self.texts[self.focus]

    def write_field(self, text: str) -> None:
        self.writes.append((self.focus, text))
        self.texts[self.focus] = text


def test_focus_moved_rereads_new_field_and_never_writes_old_text():
    ad = TwoFieldAdapter()
    app = CodaApp(ad)
    app.handle("hello")
    assert ad.texts["Subject"] == "Subject line Hello"

    ad.focus = "Body"                       # the user clicks into another field
    r = app.handle("world")
    assert r.kind == "ok"
    assert ad.texts["Body"] == "Old body World"
    assert "Subject" not in ad.texts["Body"]
    assert ad.texts["Subject"] == "Subject line Hello"


def test_sync_after_focus_move_rereads_instead_of_overwriting():
    from coda_assistive.app import FieldMoved
    ad = TwoFieldAdapter()
    app = CodaApp(ad)
    app.handle("hello")
    ad.focus = "Body"                       # moved between the read and the write
    with pytest.raises(FieldMoved):
        app._sync()
    assert ad.texts["Body"] == "Old body"   # nothing was written to the new field
    assert app.doc.text == "Old body"       # the app now holds the new field's text


def test_undo_after_focus_move_cannot_restore_old_field_text():
    ad = TwoFieldAdapter()
    app = CodaApp(ad)
    app.handle("hello")
    ad.focus = "Body"
    r = app.handle("undo that")
    assert r.kind == "error"
    assert ad.texts["Body"] == "Old body"


def test_refused_write_reports_error_and_keeps_no_phantom_text():
    from coda_assistive.platform.base import WriteRefused

    class PasswordAdapter(SimAdapter):
        def field_key(self):
            return "pw"

        def read_field_text(self):
            return ""

        def write_field(self, text):
            raise WriteRefused("That looks like a password field, so nothing was written.")

    app = CodaApp(PasswordAdapter())
    r = app.handle("hello")
    assert r.kind == "error" and "password" in r.message.lower()
    assert app.doc.text == ""
    assert app.history.actions() == []


# --- 2. a button must still be the same button (name and window) before it is clicked

def test_held_click_cancelled_when_button_name_changed():
    clock = Clock()
    ad = SimAdapter(controls=[Control("uia-1", "Send", verb="send", detail="to Pat", window="Compose")])
    app = CodaApp(ad, clock=clock)
    assert app.handle("click send").kind == "gate"
    assert "Will send" in app.handle("send it").message
    ad.controls = [Control("uia-1", "Discard", verb="delete", detail="draft", window="Compose")]
    clock.t = 9.0
    msgs = app.tick()
    assert len(msgs) == 1 and msgs[0].kind == "error"
    assert "cancel" in msgs[0].message.lower()
    assert ad.log == [] and ad.sent == []


def test_held_click_cancelled_when_window_changed():
    clock = Clock()
    ad = SimAdapter(controls=[Control("uia-1", "Send", verb="send", window="Compose")])
    app = CodaApp(ad, clock=clock)
    app.handle("click send")
    app.handle("send it")
    ad.controls = [Control("uia-1", "Send", verb="send", window="Invoice window")]
    clock.t = 9.0
    msgs = app.tick()
    assert len(msgs) == 1 and msgs[0].kind == "error"
    assert "cancel" in msgs[0].message.lower()
    assert ad.log == [] and ad.sent == []


def test_gate_confirm_cancelled_when_window_changed():
    ad = SimAdapter(controls=[Control("uia-1", "Send", verb="send", window="Compose")])
    app = CodaApp(ad)
    assert app.handle("click send").kind == "gate"
    ad.controls = [Control("uia-1", "Send", verb="send", window="Other window")]
    r = app.handle("confirm send")
    assert r.kind == "error" and "cancel" in r.message.lower()
    assert ad.sent == [] and app._pending == []


def test_gate_confirm_cancelled_when_button_name_changed():
    ad = SimAdapter(controls=[Control("uia-1", "Send", verb="send", window="Compose")])
    app = CodaApp(ad)
    assert app.handle("click send").kind == "gate"
    ad.controls = [Control("uia-1", "Archive", verb="send", window="Compose")]
    r = app.handle("confirm send")
    assert r.kind == "error" and "cancel" in r.message.lower()
    assert ad.sent == [] and app._pending == []


# --- 3. more risky phrases need the spoken gate ---------------------------------

@pytest.mark.parametrize("name,verb", [
    ("Buy now", "buy"),
    ("Place order", "order"),
    ("Yes, delete", "delete"),
    ("Transfer", "transfer"),
    ("Sign out", "sign out"),
])
def test_risky_controls_need_confirmation_wherever_the_word_sits(name, verb):
    ad = SimAdapter(controls=[Control("c1", name, verb=verb)])
    app = CodaApp(ad)
    r = app.handle("click " + name)
    assert r.kind == "gate"
    assert "hold" in r.message
    assert ad.log == []


def test_buy_it_and_confirm_sign_out_close_their_gates():
    clock = Clock()
    ad = SimAdapter(controls=[Control("buy", "Buy now", verb="buy"),
                              Control("out", "Sign out", verb="sign out")])
    app = CodaApp(ad, clock=clock)
    assert app.handle("click buy now").kind == "gate"
    r = app.handle("buy it")
    assert r.kind == "ok" and "Will buy in 8 seconds" in r.message
    clock.t = 9.0
    msgs = app.tick()
    assert len(msgs) == 1 and "Buy now" in msgs[0].message

    g = app.handle("click sign out")
    assert g.kind == "gate" and '"confirm sign out"' in g.message
    r = app.handle("confirm sign out")
    assert r.kind == "ok" and "Will sign out in 8 seconds" in r.message

# ============================================================================
# Round 2: unreadable fields, clicks that don't touch text, hand-typed text,
# more gated phrases, ambiguous buttons
# ============================================================================

class UnreadableAdapter(TwoFieldAdapter):
    """The focused field cannot be read (e.g. a password field or no text pattern)."""

    def read_field(self):
        from coda_assistive.platform.base import FieldUnreadable
        raise FieldUnreadable("password field")


def test_unreadable_field_is_not_treated_as_empty():
    from coda_assistive.platform.base import FieldUnreadable
    ad = UnreadableAdapter()
    assert isinstance(ad.texts["Subject"], str)
    try:
        text = ad.read_field()
    except FieldUnreadable as e:
        assert "password" in str(e)
    else:                                   # pragma: no cover - red before the fix
        raise AssertionError(f"an unreadable field returned {text!r}")


def test_unreadable_field_refuses_edits_and_writes_nothing():
    ad = UnreadableAdapter()
    app = CodaApp(ad)
    r = app.handle("hello")
    assert r.kind == "error"
    assert "read" in r.message.lower()
    assert ad.writes == []
    assert ad.texts["Subject"] == "Subject line"


def test_empty_readable_field_is_not_unreadable():
    ad = TwoFieldAdapter(subject="", body="Old body")
    app = CodaApp(ad)
    r = app.handle("hello")
    assert r.kind == "ok"
    assert ad.texts["Subject"] == "Hello"


class ClickChangesWorldAdapter(SimAdapter):
    """After invoke_control the world changes: focus leaves, the field is unreadable, writes break."""

    def __init__(self, controls=None, closes=False):
        super().__init__("", controls=controls)
        self.after_click = False
        self.closes = closes
        self.writes = []

    def invoke_control(self, ctrl):
        msg = super().invoke_control(ctrl)
        self.after_click = True
        return msg

    def field_key(self):
        return "" if self.after_click else "Subject"

    def read_field(self):
        from coda_assistive.platform.base import FieldUnreadable
        if self.after_click:
            raise FieldUnreadable("no field")
        return self.field

    def read_field_text(self):
        return "" if self.after_click else self.field

    def write_field(self, text):
        self.writes.append(text)
        self.field = text

    def list_controls(self):
        if self.after_click and self.closes:
            return []
        return super().list_controls()


def test_click_is_reported_and_recorded_even_if_focus_moves_afterwards():
    ad = ClickChangesWorldAdapter()
    app = CodaApp(ad)
    r = app.handle("click save")
    assert r.kind == "ok" and "Clicked" in r.message
    assert ad.writes == []
    assert any("Clicked" in a.description or "Save" in a.description
               for a in app.history.actions())


def test_held_click_is_reported_and_recorded_even_if_world_changes_afterwards():
    clock = Clock()
    ad = ClickChangesWorldAdapter(controls=[Control("send", "Send", verb="send", done="Sent it")])
    app = CodaApp(ad, clock=clock)
    app.handle("click send")
    app.handle("send it")
    clock.t = 9.0
    msgs = app.tick()
    assert len(msgs) == 1 and msgs[0].kind == "ok" and "Sent it" in msgs[0].message
    assert ad.writes == []
    assert any(a.description == "Sent it" for a in app.history.actions())


def test_click_is_still_reported_and_recorded_if_the_window_closes_mid_click():
    class ClosingAdapter(SimAdapter):
        def __init__(self):
            super().__init__("")
            self.writes = []

        def invoke_control(self, ctrl):
            self.sent.append(ctrl)
            raise RuntimeError("window closed")

        def write_field(self, text):
            self.writes.append(text)

    ad = ClosingAdapter()
    app = CodaApp(ad)
    r = app.handle("click save")
    assert "Clicked" in r.message and "Save" in r.message
    assert r.kind == "ok"
    assert ad.writes == []
    assert any("Clicked" in a.description for a in app.history.actions())


def test_hand_typed_text_is_kept_before_an_edit():
    ad = TwoFieldAdapter(subject="Hello")
    app = CodaApp(ad)
    assert app.handle("world").kind == "ok"
    assert ad.texts["Subject"] == "Hello World"
    ad.texts["Subject"] = "Hello World, typed by hand"    # the user edits the field directly
    r = app.handle("again")
    assert r.kind == "ok"
    assert ad.texts["Subject"] == "Hello World, typed by hand Again"


def test_hand_typed_change_is_what_gets_corrected():
    ad = TwoFieldAdapter(subject="Please send it to their office")
    app = CodaApp(ad)
    ad.texts["Subject"] = "Please send it to their office today"
    r = app.handle("change today to tomorrow")
    assert r.kind == "ok"
    assert ad.texts["Subject"] == "Please send it to their office tomorrow"


def test_hand_typed_text_survives_a_refused_edit_flow():
    ad = TwoFieldAdapter(subject="Hello")
    app = CodaApp(ad)
    ad.texts["Subject"] = "Hello there"
    r = app.handle("undo that")                # nothing recorded for this field text yet
    assert r.kind == "error"
    assert ad.texts["Subject"] == "Hello there"
    assert ad.writes == []


def test_two_buttons_with_the_same_name_ask_which_one():
    ad = SimAdapter(controls=[
        Control("d1", "Delete", verb="delete", window="Inbox"),
        Control("d2", "Delete", verb="delete", window="Trash"),
    ])
    app = CodaApp(ad)
    r = app.handle("click delete")
    assert r.kind == "error"
    assert "which" in r.message.lower()
    assert "Inbox" in r.message and "Trash" in r.message
    assert ad.log == [] and ad.sent == []
    assert app.policy.gate() is None
    r = app.handle("click delete in trash")
    assert r.kind == "gate"


def test_ambiguous_numbered_buttons_hint_numbers():
    ad = SimAdapter(controls=[Control("a", "Delete 1", verb="delete", window="Compose"),
                              Control("b", "Delete 2", verb="delete", window="Compose")])
    app = CodaApp(ad)
    r = app.handle("click delete")
    assert r.kind == "error" and "which" in r.message.lower()
    assert 'click delete 1' in r.message.lower()
    assert ad.log == [] and app.policy.gate() is None

# ============================================================================
# Round 4: button identity through gate + hold, full names, spoken numbers,
# line-break equivalence
# ============================================================================

class RowsAdapter(SimAdapter):
    """Buttons in a list whose ids are positional but each row has a stable identity."""

    def __init__(self, rows):
        super().__init__("")
        self.rows = list(rows)          # list of (identity, name)
        self.clicked = []

    def list_controls(self):
        from coda_assistive.platform.base import number_duplicate_names
        out = [Control(id=f"uia-{i}", name=name, verb="delete", window="Sheet", identity=ident)
               for i, (ident, name) in enumerate(self.rows, 1)]
        return number_duplicate_names(out)

    def invoke_control(self, ctrl):
        self.clicked.append(ctrl.identity)
        msg = f'Clicked "{ctrl.name}"'
        self.log.append(msg)
        return msg

    def undo_control(self, ctrl):
        self.log.append("undo")
        return "undone"


def test_hold_follows_button_identity_when_a_row_is_inserted_above():
    clock = Clock()
    ad = RowsAdapter([("r1", "Delete"), ("r2", "Delete")])
    app = CodaApp(ad, clock=clock)
    g = app.handle("click delete two")
    assert g.kind == "gate" and "Delete 2" in g.message
    r = app.handle("delete it")
    assert "Will delete in 8 seconds" in r.message
    ad.rows.insert(0, ("r0", "Delete"))      # a new row above during the hold
    clock.t = 9.0
    msgs = app.tick()
    assert len(msgs) == 1 and msgs[0].kind == "error"
    assert ad.clicked == []                    # no other row was clicked


def test_hold_clicks_the_same_button_when_its_position_changes():
    clock = Clock()
    ad = RowsAdapter([("r1", "Delete"), ("r2", "Delete")])
    app = CodaApp(ad, clock=clock)
    app.handle("click delete two")
    app.handle("delete it")
    ad.rows.insert(0, ("a0", "Archive"))     # shifts every row id, same buttons
    clock.t = 9.0
    msgs = app.tick()
    assert len(msgs) == 1 and msgs[0].kind == "ok"
    assert ad.clicked == ["r2"]


def test_gate_confirm_follows_identity_when_rows_shift():
    ad = RowsAdapter([("r1", "Delete"), ("r2", "Delete")])
    app = CodaApp(ad)
    assert app.handle("click delete two").kind == "gate"
    ad.rows.insert(0, ("a0", "Archive"))
    r = app.handle("delete it")
    assert r.kind == "ok" and "Will delete in 8 seconds" in r.message
    assert app._pending and app._pending[0].identity == "r2"


def test_gate_confirm_cancels_when_the_button_identity_is_gone():
    ad = RowsAdapter([("r1", "Delete"), ("r2", "Delete")])
    app = CodaApp(ad)
    assert app.handle("click delete two").kind == "gate"
    ad.rows = [("r1", "Delete"), ("r0", "Delete")]   # r2 replaced by another Delete
    r = app.handle("delete it")
    assert r.kind == "error"
    assert ad.clicked == []


def test_trailing_line_break_is_kept_and_new_text_stays_on_the_same_line():
    ad = TwoFieldAdapter(subject="Hello\r\n")
    app = CodaApp(ad)
    assert app.doc.text == "Hello\r\n"          # the raw field text is kept
    r = app.handle("world")
    assert r.kind == "ok"
    assert ad.texts["Subject"] == "Hello World\r\n"


def test_undo_still_works_with_crlf_and_a_trailing_break():
    ad = TwoFieldAdapter(subject="Hello\r\n")
    app = CodaApp(ad)
    app.handle("world")
    r = app.handle("undo that")
    assert r.kind == "ok" and "Undid" in r.message
    assert ad.texts["Subject"] == "Hello\r\n"  # exact original text back


# ============================================================================
# Round 5: raw line breaks end to end, row text in gate/hold, paste hint
# ============================================================================

def test_dictation_keeps_crlf_and_trailing_break():
    ad = TwoFieldAdapter(subject="Line one\r\nLine two\r\n")
    app = CodaApp(ad)
    assert app.doc.text == "Line one\r\nLine two\r\n"
    r = app.handle("world")
    assert r.kind == "ok"
    assert ad.texts["Subject"] == "Line one\r\nLine two World\r\n"


def test_undo_restores_exact_original_including_crlf():
    ad = TwoFieldAdapter(subject="Line one\r\nLine two\r\n")
    app = CodaApp(ad)
    app.handle("world")
    assert ad.texts["Subject"] == "Line one\r\nLine two World\r\n"
    r = app.handle("undo that")
    assert r.kind == "ok"
    assert ad.texts["Subject"] == "Line one\r\nLine two\r\n"


class ContextRowsAdapter(SimAdapter):
    """Rows with a stable button identity and a row text that can change under it."""

    def __init__(self, rows):
        super().__init__("")
        self.rows = [list(r) for r in rows]     # [identity, name, row context]
        self.clicked = []

    def list_controls(self):
        from coda_assistive.platform.base import number_duplicate_names
        out = [Control(id=f"uia-{i}", name=name, verb="delete", window="Sheet",
                       identity=ident, context=ctx)
               for i, (ident, name, ctx) in enumerate(self.rows, 1)]
        return number_duplicate_names(out)

    def invoke_control(self, ctrl):
        self.clicked.append(ctrl.identity)
        return f'Clicked "{ctrl.name}"'

    def undo_control(self, ctrl):
        return "undone"


def test_gate_question_names_the_row():
    ad = ContextRowsAdapter([["r1", "Delete", "Invoice 13"], ["r2", "Delete", "Invoice 14"]])
    app = CodaApp(ad)
    g = app.handle("click delete two")
    assert g.kind == "gate"
    assert "Delete 2" in g.message and "Invoice 14" in g.message
    assert "row" in g.message.lower()


def test_hold_cancels_when_the_row_text_changes_under_the_same_button():
    clock = Clock()
    ad = ContextRowsAdapter([["r1", "Delete", "Invoice 13"], ["r2", "Delete", "Invoice 14"]])
    app = CodaApp(ad, clock=clock)
    app.handle("click delete two")
    app.handle("delete it")
    ad.rows[1][2] = "Invoice 99"        # same id, identity and name: the row was reused
    clock.t = 9.0
    msgs = app.tick()
    assert len(msgs) == 1 and msgs[0].kind == "error"
    assert "row" in msgs[0].message.lower()
    assert ad.clicked == []


def test_gate_confirm_cancels_when_the_row_text_changes():
    ad = ContextRowsAdapter([["r1", "Delete", "Invoice 13"], ["r2", "Delete", "Invoice 14"]])
    app = CodaApp(ad)
    assert app.handle("click delete two").kind == "gate"
    ad.rows[1][2] = "Invoice 99"
    r = app.handle("delete it")
    assert r.kind == "error" and "row" in r.message.lower()
    assert app._pending == [] and ad.clicked == []


def test_gate_question_warns_when_a_numbered_button_has_no_readable_row():
    ad = ContextRowsAdapter([["r1", "Delete", ""], ["r2", "Delete", ""]])
    app = CodaApp(ad)
    g = app.handle("click delete two")
    assert g.kind == "gate"
    assert "can't read" in g.message.lower() and "row" in g.message.lower()


def test_after_a_paste_write_the_reply_tells_the_user_about_ctrl_z():
    ad = TwoFieldAdapter(subject="Hello")
    orig = ad.write_field

    def wf(t):
        orig(t)
        ad.last_write_method = "paste"

    ad.write_field = wf
    app = CodaApp(ad)
    r = app.handle("world")
    assert r.kind == "ok"
    assert "ctrl+z" in r.message.lower()


# ============================================================================
# Round 6: ambiguous change asks; row text compared in full, shortened spoken
# ============================================================================

def test_change_asks_when_the_word_appears_more_than_once():
    ad = SimAdapter("cat and cat")
    app = CodaApp(ad)
    r = app.handle("change cat to dog")
    assert r.kind == "error"
    assert "2 times" in r.message and "can't tell" in r.message.lower()
    assert ad.field == "cat and cat"
    assert app.doc.text == "cat and cat"


def test_change_uses_the_word_just_inserted_even_when_it_appears_elsewhere():
    ad = SimAdapter("cat food")
    app = CodaApp(ad)
    assert app.handle("cat").kind == "ok"
    r = app.handle("change cat to dog")
    assert r.kind == "ok"
    assert app.doc.text == "cat food Dog"
    assert ad.field == "cat food Dog"


def test_long_row_text_is_compared_in_full_but_shortened_in_the_question():
    clock = Clock()
    base = "Invoice 14 " + "detail " * 20
    ad = ContextRowsAdapter([["r1", "Delete", base + "alpha"], ["r2", "Delete", base + "beta"]])
    app = CodaApp(ad, clock=clock)
    g = app.handle("click delete two")
    assert g.kind == "gate"
    assert "Delete 2" in g.message
    assert "..." in g.message                     # shortened only in the spoken question
    assert (base + "beta") not in g.message
    assert app.policy.gate().target_context == base + "beta"   # full text kept for the check
    r = app.handle("delete it")
    assert r.kind == "ok" and "Will delete in 8 seconds" in r.message
    ad.rows[1][2] = base + "gamma"                # only the tail beyond the shortened text changes
    clock.t = 9.0
    msgs = app.tick()
    assert len(msgs) == 1 and msgs[0].kind == "error"
    assert "row" in msgs[0].message.lower()
    assert ad.clicked == []


def test_gate_confirm_cancels_when_only_the_tail_of_a_long_row_changes():
    base = "Invoice 14 " + "detail " * 20
    ad = ContextRowsAdapter([["r1", "Delete", base + "alpha"], ["r2", "Delete", base + "beta"]])
    app = CodaApp(ad)
    assert app.handle("click delete two").kind == "gate"
    ad.rows[1][2] = base + "gamma"
    r = app.handle("delete it")
    assert r.kind == "error" and "row" in r.message.lower()
    assert app._pending == [] and ad.clicked == []


# ============================================================================
# Round 7: wrong text arriving can be removed exactly with "scratch that"
# ============================================================================

def test_wrong_text_arrival_is_offered_and_scratch_that_removes_exactly_it():
    from coda_assistive.platform.base import WrongTextArrived

    class WrongPasteAdapter(SimAdapter):
        wrong_once = True

        def write_field(self, text):
            if not self.wrong_once:
                return super().write_field(text)
            self.wrong_once = False
            wrong = " WRONG WORDS"
            self.field = self.field + wrong
            self.last_wrong_range = (len(self.field) - len(wrong), len(self.field))
            raise WrongTextArrived(
                'The wrong text arrived in the field instead of what I wrote — it now reads "…". '
                'Say "scratch that" and I will remove exactly that text.',
                wrong_text=wrong)

    ad = WrongPasteAdapter("Hello")
    app = CodaApp(ad)
    r = app.handle("world")
    assert r.kind == "error"
    assert "wrong text" in r.message.lower() and "scratch that" in r.message.lower()
    assert ad.field == "Hello WRONG WORDS"
    r2 = app.handle("scratch that")
    assert r2.kind == "ok"
    assert "removed exactly" in r2.message.lower()
    assert ad.field == "Hello"
