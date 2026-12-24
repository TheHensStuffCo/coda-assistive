# SPDX-License-Identifier: AGPL-3.0-only
# Copyright (C) 2026 Coda Assistive contributors
"""Linux adapter (v0.3 first pass): AT-SPI text + named controls via GObject introspection.

Needs PyGObject (`python3-gi`) and the Atspi 2.0 typelib (`gir1.2-atspi-2.0`) on a
session with an accessibility bus (GNOME, KDE, Cinnamon, Xfce and Ubuntu/Mint/
Fedora/Debian all ship it). Everything is imported lazily, so this module imports
cleanly on Windows and is unit-tested there with a fake Atspi backend.

Known limits (docs/PLATFORM_MATRIX.md):
  * writes go through AT-SPI `EditableText.set_text_contents`; the app must expose it.
    No synthetic keys: key events follow the layout and cannot type arbitrary Unicode.
  * coverage is app-dependent (GTK, Firefox, LibreOffice, Chromium with a11y on).
  * password fields (role "password text") are invisible: never read, never written.
"""
from __future__ import annotations

import shutil
import subprocess

from .base import (ActionFailed, Control, FieldUnreadable, PlatformAdapter, WriteRefused,
                   canonical_text, number_duplicate_names, same_text, verb_for_name)

_ROLE_KINDS = {
    "push button": "button", "toggle button": "button", "button": "button",
    "link": "link", "menu item": "menu item", "check box": "checkbox",
    "checkbox": "checkbox", "radio button": "radio", "radio": "radio",
    "page tab": "tab", "list item": "list item", "tree item": "tree item",
}
_TEXT_ROLES = {"entry", "text"}
_PLAIN_TEXT_ROLES = {"entry"}       # single-line entries only; any other text role is a rich editor
_PASSWORD_ROLES = {"password text"}
_APPLICATION_ROLES = {"application", "desktop frame", "desktop"}
# the desktop shell's own a11y tree reports FOCUSED nodes ('Main stage') and must not be the target
_SHELL_APPS = {"gnome-shell", "mutter-devkit"}


def _load_atspi():
    try:
        import gi
        gi.require_version("Atspi", "2.0")
        from gi.repository import Atspi
        return Atspi
    except Exception:
        return None


def is_password_role(role: str) -> bool:
    return (role or "").lower() in _PASSWORD_ROLES


class LinuxAdapter(PlatformAdapter):
    def __init__(self, atspi=None, load: bool = True):
        self._A = atspi if atspi is not None else (_load_atspi() if load else None)
        self._by_id: dict[str, object] = {}
        self._by_identity: dict[str, object] = {}
        self.events: list[str] = []

    @property
    def available(self) -> bool:
        return self._A is not None

    # ------------------------------------------------------------- Atspi helpers
    def _desktop(self):
        if self._A is None:
            return None
        try:
            return self._A.get_desktop(0)
        except Exception:
            return None

    @staticmethod
    def _name(n) -> str:
        try:
            return n.get_name() or ""
        except Exception:
            return ""

    @staticmethod
    def _role(n) -> str:
        try:
            return (n.get_role_name() or "").lower()
        except Exception:
            return ""

    def _children(self, n) -> list:
        try:
            k = int(n.get_child_count())
        except Exception:
            return []
        out = []
        for i in range(min(k, 200)):
            c = None
            try:
                c = n.get_child_at_index(i)
            except Exception:
                try:
                    c = n.get_child(i)
                except Exception:
                    break
            if c is not None:
                out.append(c)
        return out

    def _state(self, n, state_name: str) -> bool:
        try:
            st = getattr(self._A.StateType, state_name)
            return bool(n.get_state_set().contains(st))
        except Exception:
            return False

    def _is_password(self, n) -> bool:
        return is_password_role(self._role(n))

    def _is_editable(self, n) -> bool:
        # the EDITABLE state is required: a read-only text box (role entry/text without
        # EDITABLE) is refused for writing, not treated as editable just because of its role
        return self._role(n) in _TEXT_ROLES and self._state(n, "EDITABLE")

    def _is_rich_editor(self, n) -> bool:
        """True for multi-line/rich editors (role 'text', e.g. Thunderbird's message body).

        Their whole text must never be replaced with set_text_contents: that can strip
        formatting. Only the new words may be inserted (or the write is refused).
        """
        role = self._role(n)
        return role in _TEXT_ROLES and role not in _PLAIN_TEXT_ROLES

    def _windows(self, root) -> list:
        """Top-level windows under every application on the bus (shell chrome skipped)."""
        out = []
        for app in self._children(root):
            if self._name(app).strip().lower() in _SHELL_APPS:
                continue
            for w in self._children(app):
                if self._role(w) not in _APPLICATION_ROLES:
                    out.append(w)
        return out

    def _active_window(self):
        """The one ACTIVE top-level window; None when none or more than one (unclear)."""
        root = self._desktop()
        if root is None:
            return None
        active = [w for w in self._windows(root) if self._state(w, "ACTIVE")]
        if len(active) != 1:
            return None
        return active[0]

    def _focused(self):
        """The FOCUSED node inside the ACTIVE window only; None when that is unclear."""
        win = self._active_window()
        if win is None:
            return None
        budget = [0]

        def walk(n, depth):
            # libadwaita / GTK4 trees are deep (a text view can sit at depth 23+)
            if depth > 30 or budget[0] > 2000:
                return None
            budget[0] += 1
            if self._state(n, "FOCUSED"):
                return n
            for c in self._children(n):
                hit = walk(c, depth + 1)
                if hit is not None:
                    return hit
            return None

        for c in self._children(win):
            hit = walk(c, 1)
            if hit is not None:
                return hit
        return None

    def _top(self, n):
        cur = n
        for _ in range(40):
            try:
                p = cur.get_parent()
            except Exception:
                p = None
            if p is None or self._role(p) in _APPLICATION_ROLES:
                break
            cur = p
        return cur

    def _walk(self, node, depth=0, budget=None):
        budget = budget if budget is not None else [0]
        if depth > 30 or budget[0] > 2000:
            return
        budget[0] += 1
        yield node
        for c in self._children(node):
            yield from self._walk(c, depth + 1, budget)

    # ------------------------------------------------------------------ text
    @staticmethod
    def _bus_name(n) -> str:
        """Bus name of the accessible's connection when the binding exposes it.

        libatspi's GI binding exposes the object path but not the D-Bus unique name;
        the application's process id identifies that connection instead.
        """
        for getter in ("get_bus_name", "get_accessible_bus_name"):
            f = getattr(n, getter, None)
            if callable(f):
                try:
                    v = f()
                except Exception:
                    v = ""
                if v:
                    return str(v)
        try:
            v = getattr(n, "bus_name", "")
            if v:
                return str(v)
        except Exception:
            pass
        try:
            return f"pid{int(n.get_process_id())}"
        except Exception:
            return ""

    @staticmethod
    def _object_path(n) -> str:
        for getter in ("get_path", "get_object_path"):
            f = getattr(n, getter, None)
            if callable(f):
                try:
                    v = f()
                except Exception:
                    v = ""
                if v:
                    return str(v)
        try:
            v = getattr(n, "path", "")
            return str(v or "")
        except Exception:
            return ""

    def _index_chain(self, n) -> str:
        parts = []
        cur = n
        for _ in range(60):
            try:
                idx = int(cur.get_index_in_parent())
            except Exception:
                idx = -1
                try:
                    p = cur.get_parent()
                    if p is not None:
                        for i, c in enumerate(self._children(p)):
                            if c is cur or c == cur:
                                idx = i
                                break
                except Exception:
                    pass
            parts.append(str(idx))
            try:
                p = cur.get_parent()
            except Exception:
                p = None
            if p is None or self._role(p) in _APPLICATION_ROLES:
                break
            cur = p
        return "/".join(reversed(parts))

    def field_key(self) -> str:
        acc = self._focused()
        if acc is None:
            return ""
        bus = self._bus_name(acc)
        path = self._object_path(acc)
        if path:
            return f"atspi:{bus}:{path}"
        win = self._name(self._top(acc))
        return f"atspi:{bus}:{win}:{self._role(acc)}:{self._name(acc)}:{self._index_chain(acc)}"

    def read_field_text(self) -> str:
        try:
            return self.read_field()
        except FieldUnreadable:
            return ""

    def read_field(self) -> str:
        """Text of the focused field; '' is empty, FieldUnreadable means we could not read it."""
        acc = self._focused()
        if acc is None:
            raise FieldUnreadable("No text field is focused, so I can't read it.")
        if self._is_password(acc):
            raise FieldUnreadable("That looks like a password field, so I can't read it.")
        if self._role(acc) not in _TEXT_ROLES:
            raise FieldUnreadable("That is not a text field, so I can't read it.")
        try:
            n = int(self._A.Text.get_character_count(acc))
            if n <= 0:
                return ""
            return self._A.Text.get_text(acc, 0, n) or ""
        except Exception as e:
            raise FieldUnreadable(f"I couldn't read that field: {e}")

    def write_field(self, text: str) -> None:
        acc = self._focused()
        if acc is None:
            raise WriteRefused("No text field is focused, so nothing was written.")
        if self._is_password(acc):
            raise WriteRefused("That looks like a password field, so nothing was written.")
        if self._role(acc) not in _TEXT_ROLES or not self._is_editable(acc):
            raise WriteRefused("I can't confirm which text field is focused, so nothing was written.")
        try:
            before = self.read_field()
        except FieldUnreadable:
            raise WriteRefused("I couldn't read that field, so I won't change it. Nothing was written.")
        if self._is_rich_editor(acc):
            self._write_rich(acc, before, text)
            return
        try:
            ok = self._A.EditableText.set_text_contents(acc, text)
        except Exception as e:
            self.events.append("write_field:failed")
            raise WriteRefused(f"Could not write to that field: {e}")
        if ok is False:
            self.events.append("write_field:refused")
            raise WriteRefused("That field did not accept the text, so nothing was written.")
        try:
            back = self.read_field()
        except FieldUnreadable:
            self.events.append("write_field:unconfirmed")
            raise WriteRefused("I couldn't read the field back to confirm the text, so I can't say it was written.")
        if same_text(back, text):
            return
        if same_text(back, before):
            self.events.append("write_field:not-arrived")
            raise WriteRefused("The text did not arrive, so nothing was written.")
        self.events.append("write_field:changed-unexpectedly")
        shown = back if len(back) <= 60 else back[:57] + "..."
        raise WriteRefused(
            f"The field didn't end up with the text I wrote — it now reads \"{shown}\". "
            f"Please check the field.")

    def _write_rich(self, acc, before: str, text: str) -> None:
        """Rich editor (role 'text'): insert new words only; never replace the whole text."""
        if same_text(before, text):
            return
        if not text.startswith(before):
            self.events.append("write_field:refused-replace")
            raise WriteRefused(
                "That looks like a rich editor, so I won't replace its whole text. Only new "
                "words added at the end can be inserted. Nothing was changed.")
        delta = text[len(before):]
        if not delta:
            return
        insert = getattr(self._A.EditableText, "insert_text", None)
        if not callable(insert):
            self.events.append("write_field:refused-rich-insert")
            raise WriteRefused(
                "That looks like a rich editor, so I won't replace its whole text, and this "
                "app doesn't offer a way to insert words only. Nothing was written.")
        try:
            ok = insert(acc, len(before), delta, len(delta))
        except Exception as e:
            self.events.append("write_field:failed")
            raise WriteRefused(f"Could not insert into that field: {e}")
        if ok is False:
            self.events.append("write_field:refused")
            raise WriteRefused("That field did not accept the words, so nothing was written.")
        try:
            back = self.read_field()
        except FieldUnreadable:
            self.events.append("write_field:unconfirmed")
            raise WriteRefused(
                "I couldn't read the field back to confirm the text, so I can't say it was written.")
        if same_text(back, text):
            return
        if same_text(back, before):
            self.events.append("write_field:not-arrived")
            raise WriteRefused("The words did not arrive, so nothing was written.")
        self.events.append("write_field:changed-unexpectedly")
        shown = back if len(back) <= 60 else back[:57] + "..."
        raise WriteRefused(
            f"The field didn't end up with the text I wrote — it now reads \"{shown}\". "
            f"Please check the field.")

    def _control_identity(self, n) -> str:
        """Bus name + object path of the accessible (stable, not a position)."""
        bus = self._bus_name(n)
        path = self._object_path(n)
        if path:
            return f"atspi:{bus}:{path}"
        return f"atspi:{bus}:idx:{self._index_chain(n)}:{self._role(n)}"

    # --------------------------------------------------------------- controls
    def list_controls(self) -> list[Control]:
        acc = self._focused()
        if acc is None:
            return []
        top = self._top(acc)
        out: list[Control] = []
        self._by_id = {}
        self._by_identity = {}
        i = 0
        for n in self._walk(top):
            if n is top:
                continue
            name = self._name(n).strip()
            kind = _ROLE_KINDS.get(self._role(n))
            if name and kind:
                cid = f"atspi-{i}"
                i += 1
                self._by_id[cid] = n
                ident = self._control_identity(n)
                if ident:
                    self._by_identity[ident] = n
                out.append(Control(id=cid, name=name, kind=kind, verb=verb_for_name(name),
                                   window=self._name(top).strip(), native_name=name,
                                   identity=ident))
        groups: dict[tuple[str, str], list[Control]] = {}
        for c in out:
            groups.setdefault((c.window, c.native_name.lower()), []).append(c)
        for grp in groups.values():
            if len(grp) > 1:
                for c in grp:
                    c.context = self._row_context(self._by_id.get(c.id))
        return number_duplicate_names(out)

    _ROW_ROLES = ("list item", "table row", "row", "tree item")

    def _row_context(self, n) -> str:
        """Text of the list/table row a control sits in; '' when it cannot be read."""
        cur = n
        for _ in range(8):
            if cur is None:
                return ""
            try:
                cur = cur.get_parent()
            except Exception:
                return ""
            if cur is None:
                return ""
            if self._role(cur) in self._ROW_ROLES:
                nm = " ".join(self._name(cur).split())
                if not nm:
                    parts = []
                    for ch in self._children(cur):
                        if self._role(ch) in ("push button", "check box", "toggle button"):
                            continue
                        t = " ".join(self._name(ch).split())
                        if t:
                            parts.append(t)
                    nm = " ".join(parts)
                return nm     # full row text; shortened only when spoken
        return ""

    def invoke_control(self, ctrl: Control) -> str:
        if ctrl.identity:
            node = self._by_identity.get(ctrl.identity)
            if node is None:
                raise ActionFailed(
                    f'Cancelled: "{ctrl.name}" is no longer the same control '
                    f'(it is missing or changed). Nothing was clicked.')
        else:
            node = self._by_id.get(ctrl.id)
            if node is None:
                raise ActionFailed(f'"{ctrl.name}" is no longer on screen.')
        expected = ctrl.native_name or ctrl.name
        now_name = self._name(node).strip()
        if now_name != expected:
            raise ActionFailed(
                f'Cancelled: the control at that spot is now "{now_name or "unnamed"}", '
                f'not "{expected}". Nothing was clicked.')
        now_win = self._name(self._top(node)).strip()
        if now_win != ctrl.window:
            raise ActionFailed(
                f'Cancelled: "{ctrl.name}" is now in "{now_win or "another window"}", '
                f'not "{ctrl.window or "the original window"}". Nothing was clicked.')
        try:
            if self._A.Action.get_n_actions(node) <= 0:
                raise ActionFailed(f'"{ctrl.name}" has no action, so nothing was clicked.')
            ok = self._A.Action.do_action(node, 0)
            if ok is False:
                raise ActionFailed(f'Could not act on "{ctrl.name}".')
        except ActionFailed:
            raise
        except Exception as e:
            raise ActionFailed(f'Could not act on "{ctrl.name}": {e}')
        return ctrl.done or f'Clicked "{ctrl.name}"'

    def undo_control(self, ctrl: Control) -> str:
        return f'"{ctrl.name}" cannot be undone inside this app.'

    def focus_field(self, name: str) -> bool:
        acc = self._focused()
        if acc is None:
            return False
        want = (name or "").strip().lower()
        if want.startswith("the "):
            want = want[4:]
        if want.endswith(" field"):
            want = want[:-6].strip()
        if not want:
            return False
        for n in self._walk(self._top(acc)):
            if self._is_password(n):
                continue
            nm = self._name(n).strip().lower()
            if nm and want in nm and self._is_editable(n):
                try:
                    self._A.Component.grab_focus(n)
                    return True
                except Exception:
                    pass
        return False

    # ------------------------------------------------------------------- TTS
    def speak(self, text: str) -> None:
        """Read back through speech-dispatcher (spd-say) or espeak if present."""
        for argv in (["spd-say", "--", text], ["espeak-ng", "--", text], ["espeak", "--", text]):
            exe = shutil.which(argv[0])
            if exe:
                try:
                    subprocess.Popen([exe] + argv[1:], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                    return
                except Exception:
                    pass
        self.events.append("speak-unavailable")
