# SPDX-License-Identifier: AGPL-3.0-only
# Copyright (C) 2026 Coda Assistive contributors
"""CodaApp: wires grammar -> policy -> document -> history -> journal -> adapter."""
from __future__ import annotations

import re
import time
from dataclasses import dataclass, field

from .core import grammar, rewrite, selector
from .core.buffer import Doc, Span
from .core.history import History
from .core.policy import Policy
from .platform.base import (ActionFailed, AmbiguousControl, FieldUnreadable, WriteRefused,
                           WrongTextArrived, same_text, split_trailing_break)

FIELD_MOVED_MSG = "The focus moved to another field, so I read that field fresh. Nothing was overwritten."
UNREADABLE_MSG = "I can't read this field, so I won't change it. Nothing was written."


class FieldMoved(RuntimeError):
    """Focus moved to a different field between reading it and writing it back."""

_W = re.compile(r"[A-Za-z0-9][A-Za-z0-9'_-]*")

_PAST = {"send": "sent", "delete": "deleted", "close": "closed", "pay": "paid",
         "submit": "submitted", "purchase": "purchased", "buy": "bought",
         "remove": "removed", "erase": "erased", "uninstall": "uninstalled",
         "quit": "quit", "post": "posted", "publish": "published", "transfer": "transferred",
         "discard": "discarded", "clear": "cleared", "reset": "reset", "format": "formatted",
         "overwrite": "overwritten", "replace": "replaced", "checkout": "checked out",
         "check out": "checked out", "deactivate": "deactivated", "unsubscribe": "unsubscribed",
         "approve": "approved", "confirm": "confirmed", "yes": "confirmed", "ok": "confirmed",
         "okay": "confirmed", "don't save": "saved", "empty trash": "emptied",
         "clear all": "cleared", "replace all": "replaced", "log out": "logged out",
         "cancel subscription": "cancelled",
         "logout": "logged out", "signout": "signed out", "reply all": "replied to all",
         "empty recycle bin": "emptied", "move to trash": "moved to trash",
         "accept": "accepted", "agree": "agreed", "install": "installed",
         "shut down": "shut down", "restart": "restarted",
         "withdraw": "withdrawn", "sell": "sold", "trade": "traded", "revoke": "revoked",
         "wipe": "wiped", "power off": "powered off", "log off": "logged off",
         "donate": "donated", "subscribe": "subscribed", "book now": "booked"}


def _past(verb: str) -> str:
    v = (verb or "").strip().lower()
    return _PAST.get(v, (v + "ed") if v else "done")


def _clip(text: str, n: int = 80) -> str:
    """Shorten text for speaking; comparisons always use the full text."""
    text = text or ""
    return text if len(text) <= n else text[: n - 3] + "..."


@dataclass
class PendingHold:
    """A confirmed destructive action waiting out its 8-second undo hold."""
    verb: str
    control_id: str
    description: str
    due: float
    control_name: str = ""
    window: str = ""
    identity: str = ""
    context: str = ""


@dataclass
class Response:
    message: str
    kind: str = "ok"           # ok | gate | error | resay
    speak: str | None = None
    data: dict = field(default_factory=dict)


class CodaApp:
    def __init__(self, adapter, clock=time.monotonic, journal=None, speaker=None):
        self.adapter = adapter
        self.clock = clock
        self.journal = journal
        self.speaker = speaker if speaker is not None else getattr(adapter, "speak", None)
        self.history = History()
        self.policy = Policy(clock=clock)
        self._field = self._adapter_field_key()   # the field the doc was read from
        self._field_ok = False                    # False = the field could not be read
        self.doc = Doc("")
        self.selection: selector.Hit | None = None
        self.corrections: list[tuple[str, str]] = []   # (heard, intended) — the pronunciation book
        self.hold_seconds = 8.0
        self._pending: list[PendingHold] = []
        self.deliveries: list[Response] = []          # messages produced by tick()
        self._paste_used = False                      # the last write went through the clipboard
        self._allow_whole_write = False               # Coda owns the whole field (own words only)
        self._wrong_range: tuple[int, int] | None = None   # text that arrived by mistake
        self._reset_field(self._field, self._read_current())

    # ---------------------------------------------------------------- internals
    def _log(self, kind: str, text: str) -> None:
        if self.journal is not None:
            self.journal.append(kind, text)

    def _drop_unsynced_text(self) -> None:
        """After a refused write, make the doc match the field again (never keep phantom text)."""
        self.doc = Doc(self._read_current() or "")
        self.selection = None

    def _adapter_field_key(self) -> str | None:
        try:
            key = self.adapter.field_key()
        except Exception:
            return None
        return None if key is None else str(key)

    def _read_current(self) -> str | None:
        """Read the focused field: '' for a readable empty field, None when unreadable."""
        try:
            text = self.adapter.read_field()
        except FieldUnreadable:
            self._field_ok = False
            return None
        except Exception:
            self._field_ok = False
            return None
        self._field_ok = True
        # Keep the raw text (line endings, trailing break): canonical form is only for
        # comparing, never for writing back.
        return "" if text is None else str(text)

    def _reset_field(self, key: str, text: str | None) -> None:
        self._field = key
        self._field_ok = text is not None
        self.doc = Doc(text or "")
        self.selection = None
        self._wrong_range = None
        self.history.clear()      # undoing into a different field would bring old text back
        note = f"field changed: {key or 'none'}"
        self._log("focus", note if text is not None else note + " (unreadable)")

    def _owns_whole_field(self) -> bool:
        """True when the whole field content is one span Coda itself put there."""
        t = self.doc.text
        return bool(t) and any(s.start == 0 and s.end == len(t) and s.end > s.start
                               for s in self.doc.spans)

    def _follow_focus(self) -> None:
        """Re-read the field when focus has moved since it was last read."""
        key = self._adapter_field_key()
        if key is None or key == self._field:
            return
        self._reset_field(key, self._read_current())

    def _refresh_before_edit(self) -> None:
        """Re-read the field before changing it.

        If the field's text differs from what Coda last wrote (hand-typed text), adopt the
        current text. An unreadable field is refused - never treated as empty.
        """
        key = self._adapter_field_key()
        if key is not None and key != self._field:
            self._reset_field(key, self._read_current())
            raise FieldMoved()
        current = self._read_current()
        if current is None:
            raise WriteRefused(UNREADABLE_MSG)
        if not same_text(current, self.doc.text):
            self.doc = Doc(current)
            self.selection = None
            self.history.clear()
            self._log("focus", "field text changed outside Coda; using the current text")

    def _sync(self) -> None:
        key = self._adapter_field_key()
        if key is not None and key != self._field:
            # Focus moved between reading the field and writing it back: read the new
            # field and never write the old field's text into it.
            self._reset_field(key, self._read_current())
            raise FieldMoved()
        if not self._field_ok:
            raise WriteRefused(UNREADABLE_MSG)
        whole = getattr(self, "_allow_whole_write", False)
        if whole:
            fn = getattr(self.adapter, "write_field_whole", None)
            if callable(fn):
                fn(self.doc.text)
            else:
                self.adapter.write_field(self.doc.text)
        else:
            self.adapter.write_field(self.doc.text)
        if getattr(self.adapter, "last_write_method", "") == "paste":
            self._paste_used = True
        back = self._read_current()
        if back is not None and not same_text(back, self.doc.text):
            # The field did not end up holding what Coda expected (for example the cursor
            # sat somewhere other than where the words were added): follow the real text
            # and move spans whose text is still unique in the field to their new place,
            # so "scratch that" / "make that" / undo still target the right words.
            old_doc = self.doc
            old_text = old_doc.text
            new_doc = Doc(back)
            for sp in old_doc.spans:
                frag = old_text[sp.start:sp.end]
                if frag and back.count(frag) == 1:
                    i = back.index(frag)
                    new_doc.spans.append(Span(new_doc._next_id, i, i + len(frag),
                                              sp.open, sp.source))
                    new_doc._next_id += 1
            for a, b in old_doc.uncertain:
                frag = old_text[a:b]
                if frag and back.count(frag) == 1:
                    i = back.index(frag)
                    new_doc.uncertain.append((i, i + len(frag)))
            new_doc.uncertain.sort()
            self.doc = new_doc
            self.selection = None

    def _record(self, verb: str, description: str, before: str, payload: dict | None = None,
                allow_whole: bool = False) -> None:
        self._allow_whole_write = allow_whole
        try:
            self._sync()                  # write first: a refused write leaves no history entry
        finally:
            self._allow_whole_write = False
        self._wrong_range = None
        self.history.record(verb, description, before, self.doc.text, payload)
        self._log("action", description)

    # -------------------------------------------------------------------- entry
    def handle(self, utterance: str, uncertain: list[str] | None = None) -> Response:
        intent = grammar.parse(utterance)
        self._paste_used = False
        self.deliveries.extend(self.tick())
        try:
            self._follow_focus()
            r = self._dispatch(intent, uncertain)
        except FieldMoved:
            return Response(FIELD_MOVED_MSG, "error")
        except WrongTextArrived as e:
            self._drop_unsynced_text()
            wr = getattr(self.adapter, "last_wrong_range", None)
            if (isinstance(wr, tuple) and len(wr) == 2 and 0 <= wr[0] < wr[1] <= len(self.doc.text)):
                self._wrong_range = (wr[0], wr[1])
            else:
                self._wrong_range = None
            return Response(str(e) or "The wrong text arrived.", "error")
        except WriteRefused as e:
            self._drop_unsynced_text()
            return Response(str(e) or "Nothing was written.", "error")
        if self._paste_used and r.kind == "ok":
            r.message = r.message + " (If anything looks wrong, press Ctrl+Z to undo the paste.)"
        return r

    def _dispatch(self, intent: grammar.Intent, uncertain: list[str] | None) -> Response:
        gate = self.policy.gate()
        if gate is not None:
            if intent.kind == "control" and intent.action == "confirm":
                word = str(intent.args.get("word", ""))
                if word == "confirm" or word.startswith("confirm ") or word in ("go ahead", "do it") \
                        or word == f"{gate.verb} it":
                    _, g = self.policy.resolve("confirm")
                    return self._execute_gated(g)
                self.policy.resolve("hold")
                return Response(f'Not confirmed. Say "confirm {gate.verb}" if you mean it.', "error")
            if intent.kind == "control" and intent.action in ("hold", "stop"):
                self.policy.resolve("hold")
                return Response("Held. Nothing was sent.")
            # Any other speech cancels the gate; the utterance is still processed normally.
            self.policy.resolve("other")

        if intent.kind == "control":
            if intent.action == "stop":
                if self._pending:
                    self._pending.clear()
                    return Response("Stopped. Nothing was sent.")
                return Response("Stopped.")
            if intent.action == "hold":
                if self._pending:
                    p = self._pending.pop()
                    return Response(f"Pulled back. Nothing was {_past(p.verb)}.")
                return Response("Nothing is waiting for confirmation.")
            if intent.action == "confirm":
                return Response("Nothing is waiting for confirmation.")
            return Response("OK.")

        if intent.kind == "type":
            return self._type(intent, uncertain)
        if intent.kind == "fix":
            return self._fix(intent)
        if intent.kind == "act":
            return self._act(intent)
        if intent.kind == "undo":
            return self._undo(intent)
        return Response("I didn't catch that. Say it again.", "error")

    # --------------------------------------------------------------------- type
    def _type(self, intent: grammar.Intent, uncertain: list[str] | None) -> Response:
        text = intent.args.get("text", "")
        if not text:
            return Response("Didn't catch that.", "error")
        self._refresh_before_edit()
        body, _ending = split_trailing_break(self.doc.text)
        if body and not body.endswith((" ", "\n", "\r", "\t")):
            text = " " + text
        rel: list[tuple[int, int]] = []
        for term in (uncertain or []):
            m = re.search(re.escape(term), text, re.IGNORECASE)
            if m:
                rel.append((m.start(), m.end()))
        before = self.doc.snapshot()
        # Add the words at the end of the last line, keeping a trailing line break last.
        self.doc.insert(len(body), text, open=True, source="dictated", uncertain_ranges=rel)
        n = len(text.split())
        desc = f"inserted {n} word" + ("" if n == 1 else "s")
        self._record("insert", desc, before, {"utterance": intent.raw})
        self.selection = None
        return Response(desc.capitalize() + ".", data={"text": text})

    # ---------------------------------------------------------------------- fix
    def _fix(self, intent: grammar.Intent) -> Response:
        self._refresh_before_edit()
        a = intent.args
        act = intent.action
        if act == "set_last_word":
            return self._set_last_word(a["word"])
        if act == "replace":
            return self._replace(a["old"], a["new"])
        if act == "scratch_last":
            return self._scratch()
        if act == "settle":
            self.doc.settle_all()
            return Response("Kept.")
        if act == "unsettle_last":
            sp = self.doc.reopen_last()
            if sp is None:
                return Response("There is nothing to reopen.", "error")
            return Response(f'Reopened "{self.doc.text[sp.start:sp.end]}" for changes.')
        if act == "select":
            return self._select(a["anchor"])
        if act == "transform":
            return self._transform(a["scope"], a["op"])
        if act == "say_again":
            return self._say_again()
        return Response("I can't do that yet.", "error")

    def _set_last_word(self, word: str) -> Response:
        span = self.doc.last_open_span()
        if span is None:
            return Response("Nothing is open to change. Use \"change X to Y\" for text already in the field.", "error")
        inside = [(s, e) for (s, e) in self.doc.uncertain if s >= span.start and e <= span.end]
        if inside:
            start, end = inside[-1]
        else:
            ws = list(_W.finditer(self.doc.text, span.start, span.end))
            if not ws:
                return Response("Nothing is open to change.", "error")
            start, end = ws[-1].start(), ws[-1].end()
        old = self.doc.text[start:end]
        new = (word or "").strip().strip("\"'")
        if not new:
            return Response("I didn't catch the correction.", "error")
        if old[:1].isupper():
            new = new[:1].upper() + new[1:]
        before = self.doc.snapshot()
        whole = self._owns_whole_field()
        self.doc.replace(start, end, new, open=False, source="repair")
        self.corrections.append((old.lower(), new))
        self._log("correction", f"{old} -> {new}")
        desc = f'changed "{old}" to "{new}"'
        self._record("fix", desc, before, allow_whole=whole)
        return Response(desc.capitalize() + ".")

    def _replace(self, old: str, new: str) -> Response:
        old = (old or "").strip().strip("\"'")
        new = (new or "").strip().strip("\"'")
        if not old or not new:
            return Response("I didn't catch that correction.", "error")
        t = self.doc.text
        low = t.lower()
        needle = old.lower()
        total = low.count(needle)
        if total == 0:
            return Response(f'I couldn\'t find "{old}" in the field.', "error")
        idx = -1
        span = self.doc.last_open_span()
        if span is not None:
            inside = low.count(needle, span.start, span.end)
            if inside == 1:
                idx = low.rfind(needle, span.start, span.end)
            elif inside > 1:
                return Response(
                    f'"{old}" appears {inside} times in what I just inserted, so I can\'t tell '
                    f'which one you mean. Nothing was changed. Say the longer phrase around '
                    f'the one you want.', "error")
        if idx < 0:
            if total > 1:
                return Response(
                    f'"{old}" appears {total} times in this field, so I can\'t tell which one '
                    f'you mean. Nothing was changed. Say the longer phrase around the one you '
                    f'want, or say "select ..." first.', "error")
            idx = low.find(needle)
        repl = new
        if t[idx:idx + 1].isupper():
            repl = new[:1].upper() + new[1:]
        before = self.doc.snapshot()
        whole = self._owns_whole_field()
        self.doc.replace(idx, idx + len(old), repl, open=False, source="repair")
        self.corrections.append((old.lower(), repl))
        self._log("correction", f"{old} -> {repl}")
        desc = f'changed "{old}" to "{repl}"'
        self._record("fix", desc, before, allow_whole=whole)
        return Response(desc.capitalize() + ".")

    def _scratch(self) -> Response:
        span = self.doc.last_open_span()
        if span is None and self._wrong_range is not None:
            ws, we = self._wrong_range
            self._wrong_range = None
            if 0 <= ws < we <= len(self.doc.text):
                wrong = self.doc.text[ws:we]
                before = self.doc.snapshot()
                self.doc.delete(ws, we)
                desc = f'removed the wrong text "{_clip(wrong, 40)}"'
                self._record("scratch", desc, before)
                return Response(f'Removed exactly the text that arrived by mistake: "{_clip(wrong, 80)}".')
        if span is None:
            return Response("Nothing is open to scratch.", "error")
        before = self.doc.snapshot()
        n = len(self.doc.text[span.start:span.end].split())
        self.doc.delete(span.start, span.end)
        desc = f"scratched the last insertion ({n} word" + ("" if n == 1 else "s") + ")"
        self._record("scratch", desc, before)
        return Response("Scratched the last insertion.")

    def _say_again(self) -> Response:
        span = self.doc.last_open_span()
        if span is None:
            return Response("There is nothing to redo.", "error")
        before = self.doc.snapshot()
        self.doc.delete(span.start, span.end)
        self._record("scratch", "discarded the last utterance", before)
        return Response("Listening again.", "resay")

    def _select(self, anchor: str) -> Response:
        hit = selector.find_anchor(self.doc.text, anchor)
        if hit is None:
            return Response(f'I can\'t find "{anchor}" in this field.', "error")
        self.selection = hit
        snip = hit.text if len(hit.text) <= 80 else hit.text[:77] + "..."
        return Response(f'Selected the {hit.kind}: "{snip}"')

    @staticmethod
    def _apply_op(chunk: str, op: str) -> str | None:
        if op == "capitalize":
            return chunk[:1].upper() + chunk[1:]
        if op == "uppercase":
            return chunk.upper()
        if op == "lowercase":
            return chunk.lower()
        if op == "bullets":
            parts = [p.strip() for p in re.split(r"(?<=[.!?])\s+|\n+", chunk.strip()) if p.strip()]
            return "\n".join(f"- {p}" for p in parts) if parts else chunk
        if op in ("shorten", "polish", "polite"):
            return rewrite.apply(chunk, op)
        return None

    def _transform(self, scope: str, op: str) -> Response:
        if scope == "selection":
            if self.selection is None:
                return Response("Nothing is selected. Say \"select ...\" first.", "error")
            sel = self.selection
            if sel.end > len(self.doc.text):
                self.selection = None
                return Response("The selection is gone.", "error")
            chunk = self.doc.text[sel.start:sel.end]
        else:
            span = self.doc.last_open_span()
            if span is not None:
                ws = list(_W.finditer(self.doc.text, span.start, span.end))
            else:
                ws = list(_W.finditer(self.doc.text))
            if not ws:
                return Response("There is no word to change.", "error")
            w = ws[-1]
            sel = selector.Hit("word", w.start(), w.end(), w.group(0))
            chunk = w.group(0)
        new = self._apply_op(chunk, op)
        if new is None:
            return Response(f'I don\'t know how to do "{op}".', "error")
        if new == chunk:
            return Response("Nothing changed.")
        before = self.doc.snapshot()
        whole = self._owns_whole_field()
        self.doc.replace(sel.start, sel.end, new, open=False, source="repair")
        if scope == "selection":
            self.selection = selector.Hit(sel.kind, sel.start, sel.start + len(new), new)
        else:
            self.selection = None
        desc = f"{op} applied to the {sel.kind}"
        self._record("transform", desc, before, allow_whole=whole)
        out = new if len(new) <= 80 else new[:77] + "..."
        return Response(f'{op.capitalize()}: "{out}"')

    # ---------------------------------------------------------------------- act
    def _readback_text(self) -> str:
        if self.selection is not None and self.selection.end <= len(self.doc.text):
            return self.doc.text[self.selection.start:self.selection.end]
        ss = selector.sentences(self.doc.text)
        return ss[-1].text if ss else self.doc.text.strip()

    def _act(self, intent: grammar.Intent) -> Response:
        a = intent.args
        if intent.action == "list_controls":
            names = [c.name for c in self.adapter.list_controls()]
            return Response(("Here: " + ", ".join(names)) if names else "I don't see any named controls here.")
        if intent.action == "readback":
            txt = self._readback_text()
            if not txt:
                return Response("Nothing to read back.", "error")
            if self.speaker:
                self.speaker(txt)
            return Response(f'"{txt}"', speak=txt)
        if intent.action == "click":
            try:
                ctrl = self.adapter.find_control(a["name"])
            except AmbiguousControl as e:
                return Response(self._ambiguous_message(e), "error")
            if ctrl is None:
                return Response(f'I can\'t find a control named "{a["name"]}" in this window.', "error")
            verb = (ctrl.verb or "click").lower()
            if self.policy.is_destructive(verb):
                say = f'"{verb} it"' if " " not in verb else f'"confirm {verb}"'
                where = f', in row "{_clip(ctrl.context, 80)}"' if ctrl.context else ""
                numbered = bool(re.search(r" \d+$", ctrl.name))
                warn = (" (I can't read the row for this one, so check which it is)"
                        if numbered and not ctrl.context else "")
                detail = f", {ctrl.detail}" if ctrl.detail else ""
                q = f'{ctrl.name}{where}{detail}{warn}? Say {say} or "hold".'
                self.policy.open(verb, ctrl.id, q, target_name=ctrl.name, target_window=ctrl.window,
                                 target_identity=ctrl.identity, target_context=ctrl.context)
                self._log("gate", q)
                return Response(q, "gate", data={"verb": verb, "control": ctrl.id})
            return self._do_click(ctrl)
        if intent.action == "focus_field":
            ok = self.adapter.focus_field(a["name"])
            return Response(f'Focused the {a["name"]} field.' if ok else f'I can\'t find a field called "{a["name"]}".',
                            "ok" if ok else "error")
        return Response("I can't do that yet.", "error")

    @staticmethod
    def _ambiguous_message(e: AmbiguousControl) -> str:
        places = []
        for c in e.candidates:
            where = c.window or c.detail or c.id
            places.append(f'{c.name} in "{where}"' if where else c.name)
        windows = {c.window for c in e.candidates}
        if len(windows) == 1:
            hint = f'Say "click {e.name} 1" or "click {e.name} 2".'
        else:
            hint = f'Say "click {e.name} in <window>".'
        return (f'There is more than one "{e.name}": ' + "; ".join(places) + f". Which one? {hint}")

    def _do_click(self, ctrl) -> Response:
        # A click never writes to the text field. Once the click has happened it is always
        # reported and recorded, whatever happens to focus or the window afterwards.
        before = self.doc.snapshot()
        try:
            res = self.adapter.invoke_control(ctrl) or f'Clicked "{ctrl.name}".'
        except ActionFailed as e:
            msg = str(e) or f'Could not click "{ctrl.name}".'
            self._log("error", msg)
            return Response(msg if msg.endswith(".") else msg + ".", "error")
        except Exception as e:  # pragma: no cover - depends on the live desktop
            res = f'Clicked "{ctrl.name}", but the app then reported an error: {e}.'
        self.history.record((ctrl.verb or "click").lower(), res, before, self.doc.text,
                            {"control": ctrl.id})
        self._log("action", res)
        return Response(res if res.endswith(".") else res + ".")

    @staticmethod
    def _row_changed(name: str, was: str, now: str) -> str:
        return (f'Cancelled: the row under "{name}" changed (it read "{_clip(was, 80) or "unreadable"}" '
                f'when you asked, now "{_clip(now, 80) or "unreadable"}"). Nothing was clicked.')

    def _find_target(self, identity: str, control_id: str):
        """Re-find a control in a fresh listing: by stable identity when there is one."""
        ctrls = self.adapter.list_controls()
        if identity:
            return next((c for c in ctrls if c.identity == identity), None)
        return next((c for c in ctrls if c.id == control_id), None)

    def tick(self, now: float | None = None) -> list[Response]:
        """Fire held destructive actions whose 8 seconds are up. Returns messages."""
        t = self.clock() if now is None else now
        ready = [p for p in self._pending if p.due <= t]
        out: list[Response] = []
        for p in ready:
            self._pending.remove(p)
            ctrl = self._find_target(p.identity, p.control_id)
            if ctrl is None:
                msg = (f'Cancelled: "{p.control_name}" is no longer the same control '
                       f'(it is missing or changed). Nothing was clicked.' if p.identity
                       else "That control is gone now.")
                if p.identity:
                    self._log("hold", msg)
                out.append(Response(msg, "error"))
                continue
            if ctrl.name != p.control_name or ctrl.window != p.window:
                msg = (f'Cancelled: "{p.control_name}" is no longer the same control '
                       f'(its name or window changed). Nothing was clicked.')
                self._log("hold", msg)
                out.append(Response(msg, "error"))
                continue
            if ctrl.context != p.context:
                msg = self._row_changed(p.control_name, p.context, ctrl.context)
                self._log("hold", msg)
                out.append(Response(msg, "error"))
                continue
            out.append(self._do_click(ctrl))
        return out

    def _execute_gated(self, g) -> Response:
        ctrl = self._find_target(g.target_identity, g.target)
        if ctrl is None:
            if g.target_identity:
                msg = (f'Cancelled: "{g.target_name}" is no longer the same control '
                       f'(it is missing or changed). Nothing was clicked.')
                self._log("gate", msg)
                return Response(msg, "error")
            return Response("That control is gone now.", "error")
        if ctrl.name != g.target_name or ctrl.window != g.target_window:
            msg = (f'Cancelled: "{g.target_name}" is no longer the same control '
                   f'(its name or window changed). Nothing was clicked.')
            self._log("gate", msg)
            return Response(msg, "error")
        if ctrl.context != getattr(g, "target_context", ""):
            msg = self._row_changed(g.target_name, getattr(g, "target_context", ""), ctrl.context)
            self._log("gate", msg)
            return Response(msg, "error")
        detail = f", {ctrl.detail}" if ctrl.detail else ""
        desc = f"{ctrl.name}{detail}"
        due = self.clock() + self.hold_seconds
        self._pending.append(PendingHold(verb=g.verb, control_id=ctrl.id, description=desc, due=due,
                                         control_name=ctrl.name, window=ctrl.window,
                                         identity=ctrl.identity, context=ctrl.context))
        self._log("hold", f"will {g.verb} in {int(self.hold_seconds)} s: {desc}")
        return Response(
            f'Will {g.verb} in {int(self.hold_seconds)} seconds. '
            f'Say "undo the {g.verb}" or "hold" to pull it back.'
        )

    # --------------------------------------------------------------------- undo
    def _revert(self, a) -> None:
        cid = a.payload.get("control")
        text_action = not cid or a.before != self.doc.text
        whole = self._owns_whole_field() if text_action else False
        if text_action:
            self.doc.restore(a.before)
        self.selection = None
        self._wrong_range = None
        if cid:
            ctrl = next((c for c in self.adapter.list_controls() if c.id == cid), None)
            if ctrl is not None:
                self.adapter.undo_control(ctrl)
        if text_action:
            self._allow_whole_write = whole
            try:
                self._sync()      # undoing a click never writes to the text field
            finally:
                self._allow_whole_write = False
        self._log("undo", a.description)

    def _undo(self, intent: grammar.Intent) -> Response:
        if intent.action == "redo":
            self._refresh_before_edit()
            a = self.history.redo_last()
            if a is None:
                return Response("Nothing to redo.", "error")
            whole = self._owns_whole_field()
            self.doc.restore(a.after)
            self._allow_whole_write = whole
            try:
                self._sync()
            finally:
                self._allow_whole_write = False
            self.selection = None
            self._wrong_range = None
            return Response(f"Redid: {a.description}.")
        if intent.action == "last":
            if self._pending:
                p = self._pending.pop()
                return Response(f"Pulled back. Nothing was {_past(p.verb)}.")
            self._refresh_before_edit()
            a = self.history.undo_last()
            if a is None:
                return Response("Nothing to undo.", "error")
            self._revert(a)
            return Response(f"Undid: {a.description}.")
        if intent.action == "named":
            verb = intent.args["verb"].strip().lower()
            for i in range(len(self._pending) - 1, -1, -1):
                if self._pending[i].verb == verb:
                    p = self._pending.pop(i)
                    return Response(f"Pulled back. Nothing was {_past(p.verb)}.")
            self._refresh_before_edit()
            popped = self.history.undo_named(verb)
            if not popped:
                return Response(f'There is no "{verb}" in the recent actions.', "error")
            matched = popped[-1]
            self._revert(matched)
            return Response(f"Undid: {matched.description}.")
        return Response("I can't undo that.", "error")
