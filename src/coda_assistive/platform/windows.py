# SPDX-License-Identifier: AGPL-3.0-only
# Copyright (C) 2026 Coda Assistive contributors
"""Windows adapter: UI Automation for text + named controls, clipboard/SendInput fallback.

Security notes (see docs/THREAT_MODEL.md):
  * reads only the focused control; password fields (UIA IsPassword) are invisible;
  * writes only to an identified plain-text field (Edit/Document, IsPassword False);
    password fields and unidentified controls are refused on every path, paste included;
  * no global keyboard hook - the switch is bound elsewhere (Raw Input, v0.2);
  * nothing here touches the network or persists data.
"""
from __future__ import annotations

import ctypes
import sys
import time

from .base import (ActionFailed, Control, FieldUnreadable, PlatformAdapter, WriteRefused,
                   WrongTextArrived, canonical_text, number_duplicate_names, same_text,
                   verb_for_name)

_CF_UNICODETEXT = 13
_GMEM_MOVEABLE = 0x0002

_KIND_MAP = {
    "ButtonControl": "button",
    "SplitButtonControl": "button",
    "MenuItemControl": "menu item",
    "HyperlinkControl": "link",
    "TabItemControl": "tab",
    "CheckBoxControl": "checkbox",
    "RadioButtonControl": "radio",
    "ListItemControl": "list item",
    "TreeItemControl": "tree item",
}

# verbs that make a control destructive - shared with base.verb_for_name
_verb_for_name = verb_for_name


def _user32_kernel32():
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    user32.OpenClipboard.argtypes = [ctypes.c_void_p]
    user32.OpenClipboard.restype = ctypes.c_int
    user32.EmptyClipboard.restype = ctypes.c_int
    user32.CloseClipboard.restype = ctypes.c_int
    user32.SetClipboardData.argtypes = [ctypes.c_uint, ctypes.c_void_p]
    user32.SetClipboardData.restype = ctypes.c_void_p
    user32.GetClipboardData.argtypes = [ctypes.c_uint]
    user32.GetClipboardData.restype = ctypes.c_void_p
    user32.EnumClipboardFormats.argtypes = [ctypes.c_uint]
    user32.EnumClipboardFormats.restype = ctypes.c_uint
    kernel32.GlobalAlloc.argtypes = [ctypes.c_uint, ctypes.c_size_t]
    kernel32.GlobalAlloc.restype = ctypes.c_void_p
    kernel32.GlobalLock.argtypes = [ctypes.c_void_p]
    kernel32.GlobalLock.restype = ctypes.c_void_p
    kernel32.GlobalUnlock.argtypes = [ctypes.c_void_p]
    kernel32.GlobalUnlock.restype = ctypes.c_int
    return user32, kernel32


def _open_clipboard(user32) -> None:
    for _ in range(20):
        if user32.OpenClipboard(None):
            return
        time.sleep(0.025)
    raise OSError("The clipboard is busy; try again.")


def clipboard_set(text: str) -> None:
    if sys.platform != "win32":
        raise OSError("clipboard_set is Windows-only")
    user32, kernel32 = _user32_kernel32()
    data = (text + "\0").encode("utf-16-le")
    _open_clipboard(user32)
    try:
        user32.EmptyClipboard()
        h = kernel32.GlobalAlloc(_GMEM_MOVEABLE, len(data))
        if not h:
            raise MemoryError("GlobalAlloc failed")
        p = kernel32.GlobalLock(h)
        if not p:
            raise MemoryError("GlobalLock failed")
        ctypes.memmove(p, data, len(data))
        kernel32.GlobalUnlock(h)
        if not user32.SetClipboardData(_CF_UNICODETEXT, h):
            raise OSError("SetClipboardData failed")
    finally:
        user32.CloseClipboard()


def clipboard_get() -> str:
    if sys.platform != "win32":
        raise OSError("clipboard_get is Windows-only")
    user32, kernel32 = _user32_kernel32()
    _open_clipboard(user32)
    try:
        h = user32.GetClipboardData(_CF_UNICODETEXT)
        if not h:
            return ""
        p = kernel32.GlobalLock(h)
        if not p:
            return ""
        try:
            return ctypes.wstring_at(p)
        finally:
            kernel32.GlobalUnlock(h)
    finally:
        user32.CloseClipboard()


def send_ctrl_a() -> None:
    """Select all in the focused control (used before pasting so text is replaced)."""
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    vk_control, vk_a, key_up = 0x11, 0x41, 0x0002
    user32.keybd_event(vk_control, 0, 0, 0)
    user32.keybd_event(vk_a, 0, 0, 0)
    user32.keybd_event(vk_a, 0, key_up, 0)
    user32.keybd_event(vk_control, 0, key_up, 0)


def send_ctrl_v() -> None:
    """Paste the clipboard into the focused control (fallback path only)."""
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    vk_control, vk_v, key_up = 0x11, 0x56, 0x0002
    user32.keybd_event(vk_control, 0, 0, 0)
    user32.keybd_event(vk_v, 0, 0, 0)
    user32.keybd_event(vk_v, 0, key_up, 0)
    user32.keybd_event(vk_control, 0, key_up, 0)


def send_delete() -> None:
    """Press Delete in the focused control (used only after a verified range selection)."""
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    vk_delete, key_up = 0x2E, 0x0002
    user32.keybd_event(vk_delete, 0, 0, 0)
    user32.keybd_event(vk_delete, 0, key_up, 0)


def clipboard_has_other_formats() -> bool:
    """True when the clipboard holds non-text content (an image, files...) we could not put back."""
    if sys.platform != "win32":
        return False
    user32, _ = _user32_kernel32()
    _open_clipboard(user32)
    try:
        has_text = False
        other = False
        fmt = 0
        while True:
            fmt = user32.EnumClipboardFormats(fmt)
            if not fmt:
                break
            if fmt in (_CF_UNICODETEXT, 1):   # 1 = CF_TEXT
                has_text = True
            else:
                other = True
        return other and not has_text
    finally:
        user32.CloseClipboard()


def _short(text: str, n: int = 60) -> str:
    return text if len(text) <= n else text[: n - 3] + "..."


class WindowsAdapter(PlatformAdapter):
    """v0.1: focused-control text via UI Automation, named controls via UIA tree walk."""

    def __init__(self):
        if sys.platform != "win32":
            raise OSError("WindowsAdapter requires Windows")
        try:
            import uiautomation as auto
            self._auto = auto
        except Exception:
            self._auto = None
        self._by_id: dict[str, object] = {}
        self._by_identity: dict[str, object] = {}
        self.events: list[str] = []
        self.last_write_method = ""       # "setvalue" | "paste" | "delete" | "" after the last write
        self.allow_whole_replace = False   # set only for Coda's own whole-field text
        self.last_wrong_range = None       # (start, end) of text that arrived by mistake
        self.PASTE_WAIT_SECONDS = 5.0      # keep Coda's words on the clipboard this long

    # -- helpers ---------------------------------------------------------------
    def _focused(self):
        if self._auto is None:
            return None
        try:
            return self._auto.GetFocusedControl()
        except Exception:
            return None

    def _top(self, c):
        try:
            return c.GetTopLevelControl()
        except Exception:
            return c

    @staticmethod
    def _control_name(c) -> str:
        try:
            return (c.Name or "").strip()
        except Exception:
            return ""

    def _window_key(self, c) -> str:
        """Name of the top-level window a control belongs to (handle if it has no name)."""
        top = self._top(c)
        name = self._control_name(top)
        if name:
            return name
        try:
            return f"hwnd:{int(top.NativeWindowHandle)}"
        except Exception:
            return ""

    def _control_identity(self, c) -> str:
        """Stable identity of the actual UI element: UIA RuntimeId (not its position)."""
        try:
            rid = c.GetRuntimeId()
            if rid:
                return "uia:" + "-".join(str(x) for x in rid)
        except Exception:
            pass
        try:
            return (f"uia:{c.ProcessId}:{c.NativeWindowHandle}:"
                    f"{c.ControlTypeName}:{self._control_name(c)}")
        except Exception:
            return ""

    def _field_key(self, c) -> str:
        return self._control_identity(c)

    _TEXT_TYPES = ("EditControl", "DocumentControl")
    _BROWSER_CLASS_WORDS = ("chrome_widgetwin", "mozillawindow", "webview", "applicationframe")

    def _is_plain_edit(self, c) -> bool:
        """True only for a known plain Windows Edit control (window class exactly 'Edit',
        an EditControl, not inside a browser or web view)."""
        try:
            tname = c.ControlTypeName or ""
            cls = getattr(c, "ClassName", "") or ""
        except Exception:
            return False
        if tname != "EditControl" or cls.lower() != "edit":
            return False
        try:
            top = self._top(c)
            topcls = (getattr(top, "ClassName", "") or "").lower() if top is not None else ""
        except Exception:
            topcls = ""
        if any(w in topcls for w in self._BROWSER_CLASS_WORDS):
            return False
        return True

    def _is_rich_field(self, c) -> bool:
        """True unless this is a known plain Windows Edit control.

        DocumentControl (Word, browsers' documents, rich editors), RichEdit controls
        (WordPad, Notepad on Windows 11), browser/web-view edits, QTextEdit and any unknown
        edit control count as rich: ValuePattern.SetValue would strip formatting or the
        control may not be a plain edit at all. Rich fields are changed only by selecting
        the exact words/range and pasting or deleting them.
        """
        return not self._is_plain_edit(c)

    def _selection_info(self, c):
        """(selected_text, start_offset, end_offset) of the focused control, or None."""
        try:
            tp = c.GetTextPattern()
        except Exception:
            tp = None
        if tp is None:
            return None
        try:
            sels = tp.GetSelection()
        except Exception:
            return None
        if not sels:
            return None
        sel = sels[0]
        try:
            selected = sel.GetText(-1) or ""
        except Exception:
            selected = ""
        try:
            pre = tp.DocumentRange.Clone()
            if not pre.MoveEndpointByRange(1, sel, 0):     # end of doc range -> start of selection
                return None
            offset = len(pre.GetText(-1) or "")
            post = tp.DocumentRange.Clone()
            if not post.MoveEndpointByRange(1, sel, 1):    # end of doc range -> end of selection
                return None
            end_off = len(post.GetText(-1) or "")
        except Exception:
            return None
        if end_off < offset:
            return None
        if end_off > offset and not selected:
            selected = "(some selected text)"
        return selected, offset, end_off

    @staticmethod
    def _range_diff(current: str, wanted: str):
        """(start, end, old, new): the one span of `current` that `wanted` replaces.

        The span is widened to whole words on shared edges, so changing \"two\" to
        \"three\" selects \"two\" (not just \"wo\") and \"cat\" to \"cats\" selects
        \"cat\". A pure addition at a word boundary (\"Hello\" -> \"Hello World\") stays an
        insertion at the cursor.
        """
        if current == wanted:
            return 0, 0, "", ""
        n, m = len(current), len(wanted)
        i = 0
        while i < n and i < m and current[i] == wanted[i]:
            i += 1
        j = 0
        max_j = min(n - i, m - i)
        while j < max_j and current[n - 1 - j] == wanted[m - 1 - j]:
            j += 1
        start, end = i, n - j
        new_start, new_end = i, m - j

        def wordish(ch: str) -> bool:
            return ch.isalnum() or ch in "'_"

        old = current[start:end]
        new = wanted[new_start:new_end]
        if old:
            # widen a replacement to whole words on shared edges; a pure deletion is
            # removed exactly (deleting "s" from "cats" already gives "cat") and is not
            # widened into neighbouring text that happens to be in the same word
            widen = bool(new) and wordish(old[0]) and wordish(old[-1])
            left_word = right_word = widen
        elif new:
            left_word = wordish(new[0])
            right_word = wordish(new[-1])
        else:
            left_word = right_word = False
        if left_word:
            while (start > 0 and new_start > 0
                   and current[start - 1] == wanted[new_start - 1]
                   and wordish(current[start - 1])):
                start -= 1
                new_start -= 1
        if right_word:
            while (end < n and new_end < m
                   and current[end] == wanted[new_end]
                   and wordish(current[end])):
                end += 1
                new_end += 1
        return start, end, current[start:end], wanted[new_start:new_end]

    @staticmethod
    def _plain_range_diff(current: str, wanted: str):
        """Minimal (start, end, old, new) with no word widening (for wrong-text detection)."""
        if current == wanted:
            return 0, 0, "", ""
        n, m = len(current), len(wanted)
        i = 0
        while i < n and i < m and current[i] == wanted[i]:
            i += 1
        j = 0
        max_j = min(n - i, m - i)
        while j < max_j and current[n - 1 - j] == wanted[m - 1 - j]:
            j += 1
        return i, n - j, current[i:n - j], wanted[i:m - j]

    def _field_state(self, c) -> str:
        """'writable' | 'password' | 'unknown' - unknown unless a plain text field is certain."""
        if c is None:
            return "unknown"
        try:
            pw = c.IsPassword
        except Exception:
            return "unknown"
        if pw is None:
            return "unknown"
        if bool(pw):
            return "password"
        try:
            tname = c.ControlTypeName or ""
        except Exception:
            return "unknown"
        if tname not in self._TEXT_TYPES:
            return "unknown"
        return "writable"

    def _still_focused(self, c) -> bool:
        """True when the control Coda read is still the focused control (focus did not move)."""
        fc = self._focused()
        if fc is None:
            return False
        if fc is c:
            return True
        a, b = self._control_identity(fc), self._control_identity(c)
        return bool(a) and a == b

    def field_key(self) -> str:
        c = self._focused()
        if c is None:
            return ""
        return self._field_key(c)

    # -- text --------------------------------------------------------------------
    def _read_value(self, c) -> str:
        """Text of an already-identified text control; FieldUnreadable if it cannot be read.

        Rich fields are read through TextPattern so the text matches the ranges used for
        corrections; plain Edit controls may use ValuePattern.
        """
        rich = self._is_rich_field(c)
        if not rich:
            try:
                vp = c.GetValuePattern()
            except Exception:
                vp = None
            if vp is not None:
                try:
                    return vp.Value or ""
                except Exception:
                    pass
        tp_text = None
        try:
            tp = c.GetTextPattern()
        except Exception:
            tp = None
        if tp is not None:
            try:
                tp_text = tp.DocumentRange.GetText(-1) or ""
            except Exception:
                tp_text = None
        vp_text = None
        try:
            vp = c.GetValuePattern()
        except Exception:
            vp = None
        if vp is not None:
            try:
                vp_text = vp.Value or ""
            except Exception:
                vp_text = None
        if rich and tp_text is not None:
            # Chrome's textarea TextPattern adds one paragraph mark at the very end that
            # is not in the value; when Value matches TextPattern up to that single
            # trailing break, use Value (the real text) so diffs and the caret agree.
            if vp_text is not None and (tp_text == vp_text
                                        or (tp_text.startswith(vp_text)
                                            and tp_text[len(vp_text):] in ("\r", "\n", "\r\n"))):
                return vp_text
            return tp_text
        if not rich and vp_text is not None:
            return vp_text
        if tp_text is not None:
            return tp_text
        if vp_text is not None:
            return vp_text
        raise FieldUnreadable("I couldn't read that field.")

    def read_field(self) -> str:
        """'' = readable and empty; FieldUnreadable = nothing focused, password, or unreadable."""
        c = self._focused()
        state = self._field_state(c)
        if state == "password":
            self.events.append("read_field:refused-password")
            raise FieldUnreadable("That looks like a password field, so I can't read it.")
        if state != "writable":
            self.events.append("read_field:refused-unknown")
            raise FieldUnreadable("I can't confirm which text field is focused, so I can't read it.")
        return self._read_value(c)

    def read_field_text(self) -> str:
        try:
            return self.read_field()
        except FieldUnreadable:
            return ""

    def _write_check(self, c, before: str, wanted: str) -> None:
        """Read the field back after a write; raise WriteRefused unless the text arrived."""
        back = None
        for _ in range(8):
            try:
                back = self._read_value(c)
            except FieldUnreadable:
                self.events.append("write_field:unconfirmed")
                raise WriteRefused("I couldn't read the field back to confirm the text was written.")
            if same_text(back, wanted):
                return
            time.sleep(0.15)          # some apps (Word) take a moment to refresh their text
        if same_text(back, before):
            self.events.append("write_field:not-arrived")
            raise WriteRefused("The text did not arrive, so nothing was written.")
        self.events.append("write_field:changed-unexpectedly")
        raise WriteRefused(
            f"The field didn't end up with the text I wrote — it now reads \"{_short(back)}\". "
            f"Please check the field.")

    def write_field_whole(self, text: str) -> None:
        """Allow replacing the whole field (only for Coda's own words in an empty field)."""
        self.allow_whole_replace = True
        try:
            self.write_field(text)
        finally:
            self.allow_whole_replace = False

    def write_field(self, text: str) -> None:
        self.last_wrong_range = None
        c = self._focused()
        state = self._field_state(c)
        if state == "password":
            self.events.append("write_field:refused-password")
            raise WriteRefused("That looks like a password field, so nothing was written.")
        if state != "writable":
            self.events.append("write_field:refused-unknown")
            raise WriteRefused("I can't confirm which text field is focused, so nothing was written.")
        try:
            current = self._read_value(c)      # never write a field we could not read
        except FieldUnreadable:
            self.events.append("write_field:refused-unreadable")
            raise WriteRefused("I couldn't read that field, so I won't change it. Nothing was written.")
        if not self._still_focused(c):
            self.events.append("write_field:refused-focus-moved")
            raise WriteRefused("The focus moved to another field before I wrote, so nothing was written.")
        vp = None
        if not self._is_rich_field(c):
            try:
                vp = c.GetValuePattern()
            except Exception:
                vp = None
        else:
            self.events.append("write_field:paste-only-rich")
        if vp is not None:
            try:
                if vp.IsReadOnly:
                    raise WriteRefused("That field is read-only, so nothing was written.")
            except WriteRefused:
                raise
            except Exception:
                pass
            try:
                vp.SetValue(text)
            except Exception:
                pass
            else:
                self._write_check(c, current, text)
                self.last_write_method = "setvalue"
                return
        self._paste_fallback(c, current, text)

    def _select_text_range(self, c, start: int, end: int, old: str = "") -> bool:
        """Select only the exact words with a UIA TextPattern range.

        First tries moving the range by character offsets. In Word documents with tables
        the character counts from UIA movement do not match the document text (table
        marks), so when that selection is not exactly `old` it falls back to UIA's own
        text search (FindText), picking the occurrence that matches the target offset.
        Returns True only when the selection read back is exactly the expected words at
        the expected offsets.
        """
        try:
            tp = c.GetTextPattern()
        except Exception:
            tp = None
        if tp is None:
            return False
        try:
            doc = tp.DocumentRange
            full = doc.GetText(-1) or ""
            rng = doc.Clone()
            if start > 0:
                rng.MoveEndpointByUnit(0, 0, start)
            if end < len(full):
                rng.MoveEndpointByUnit(1, 0, -(len(full) - end))
            if rng.Select() and (not old or self._selection_matches(c, old, start, end)):
                return True
            if not old:
                return False
            # UIA text search fallback (e.g. Word tables)
            occ = full[:start].count(old)
            search = doc.Clone()
            found = None
            seen = -1
            for _ in range(200):
                found = search.FindText(old, False, False)
                if found is None:
                    break
                seen += 1
                if seen >= occ:
                    break
                search.MoveEndpointByRange(0, found, 1)
                found = None
            if found is None:
                return False
            if not found.Select():
                return False
            return self._selection_matches(c, old, start, end)
        except Exception:
            return False

    def _selection_matches(self, c, expected: str, start: int, end: int) -> bool:
        info = self._selection_info(c)
        return bool(info is not None and info[0] == expected
                    and info[1] == start and info[2] == end)

    def _restore_caret(self, c, offset: int) -> None:
        """Put the cursor back at `offset` and leave nothing selected (best effort)."""
        try:
            tp = c.GetTextPattern()
            doc = tp.DocumentRange
            full_len = len(doc.GetText(-1) or "")
            rng = doc.Clone()
            offset = max(0, min(offset, full_len))
            if offset > 0:
                rng.MoveEndpointByUnit(0, 0, offset)
            if offset < full_len:
                rng.MoveEndpointByUnit(1, 0, -(full_len - offset))
            rng.Select()
            info = self._selection_info(c)
            if info is not None and info[0]:
                # table marks skewed the movement: collapse the selection using FindText
                found = doc.Clone().FindText(info[0], False, False)
                if found is None:
                    found = doc.Clone().FindText(info[0], True, False)
                if found is not None:
                    zero = doc.Clone()
                    zero.MoveEndpointByRange(0, found, 1)
                    zero.MoveEndpointByRange(1, zero, 0)
                    zero.Select()
        except Exception:
            pass

    def _clipboard_for_paste(self, text: str) -> str:
        """Put Coda's words on the clipboard and verify they are still there. Returns the old text."""
        if clipboard_has_other_formats():
            raise WriteRefused("The clipboard holds something other than text; I left it alone and nothing was written.")
        try:
            old = clipboard_get()
        except OSError as e:
            raise WriteRefused(f"The clipboard is busy ({e}); nothing was written.")
        try:
            clipboard_set(text)
        except OSError as e:
            raise WriteRefused(f"Couldn't reach the clipboard ({e}); nothing was written.")
        try:
            now_clip = clipboard_get()
        except OSError:
            now_clip = None
        if now_clip != text:
            # Another app put something on the clipboard; leave it alone and do not paste.
            self.events.append("write_field:refused-clipboard-changed")
            raise WriteRefused(
                "The clipboard changed before I could paste (another app copied something), "
                "so I left it alone and nothing was written.")
        return old

    @staticmethod
    def _restore_clipboard(old: str, ours: str) -> None:
        try:
            if clipboard_get() == ours:
                clipboard_set(old)      # only if nobody copied anything newer
        except Exception:
            pass

    @staticmethod
    def _normalized_with_map(text: str) -> tuple[str, list[int]]:
        """Line-ending-normalized text plus a map from normalized index to raw index."""
        out: list[str] = []
        idx: list[int] = []
        i = 0
        while i < len(text):
            ch = text[i]
            if ch == "\r":
                if i + 1 < len(text) and text[i + 1] == "\n":
                    i += 1
                ch = "\n"
            out.append(ch)
            idx.append(i)
            i += 1
        idx.append(len(text))
        return "".join(out), idx

    @classmethod
    def _clip_in(cls, text: str, clip: str) -> bool:
        """True when `clip` appears in `text` (ignoring line-ending style)."""
        if not clip or not text:
            return False
        if clip in text:
            return True
        norm_text, _ = cls._normalized_with_map(text)
        norm_clip, _ = cls._normalized_with_map(clip)
        return bool(norm_clip) and norm_clip in norm_text

    @classmethod
    def _clip_position(cls, text: str, clip: str):
        """(raw_start, raw_length) of `clip` in `text` if it appears exactly once, else None."""
        if not clip or not text:
            return None
        if text.count(clip) == 1:
            return text.index(clip), len(clip)
        norm_text, nmap = cls._normalized_with_map(text)
        norm_clip, _ = cls._normalized_with_map(clip)
        if not norm_clip or norm_text.count(norm_clip) != 1:
            return None
        k = norm_text.index(norm_clip)
        return nmap[k], nmap[k + len(norm_clip)] - nmap[k]

    def _paste_and_wait(self, c, before: str, expected: str, clip_text: str, old_clip: str) -> None:
        """Send Ctrl+V and keep Coda's words on the clipboard until they are in the field.

        Some apps (Word) read the clipboard late after Ctrl+V, and the field can change for
        other reasons (the user typing) before the paste happens - a change alone is not
        proof the app read the clipboard. While waiting we look at what changed:
        - Coda's words arrived (alone or together with something the user typed): the old
          clipboard is put back and the caller follows the real field text.
        - the old clipboard text was clearly pasted instead (and Coda's words did not
          arrive): the old clipboard is put back and WrongTextArrived is raised. Only text
          that came from the clipboard is ever offered for "scratch that".
        - anything else (e.g. a keypress): Coda's words stay on the clipboard and we keep
          waiting up to PASTE_WAIT_SECONDS. If they never appear, Coda's words are left on
          the clipboard in case the app pastes them late.
        """
        try:
            send_ctrl_v()
        except Exception:
            self._restore_clipboard(old_clip, clip_text)
            raise
        deadline = time.monotonic() + self.PASTE_WAIT_SECONDS
        back = None
        wrong = None
        while True:
            time.sleep(0.1)
            try:
                back = self._read_value(c)
            except FieldUnreadable:
                back = None
            if back is not None:
                if same_text(back, expected):
                    self._restore_clipboard(old_clip, clip_text)
                    self.last_write_method = "paste"
                    return
                if not same_text(back, before):
                    _s, _e, _old, new = self._plain_range_diff(before, back)
                    old_came = (bool(old_clip) and old_clip != clip_text
                                and self._clip_in(new, old_clip))
                    if old_came:
                        wrong = back
                        break
                    if self._clip_in(new, clip_text):
                        # Coda's words arrived, possibly with something the user typed too:
                        # keep both and let the caller follow the real field text.
                        self._restore_clipboard(old_clip, clip_text)
                        self.last_write_method = "paste"
                        return
            if time.monotonic() >= deadline:
                break
        if wrong is not None:
            self._restore_clipboard(old_clip, clip_text)
            start, end, old, new = self._plain_range_diff(before, wrong)
            pure_insert = (old == "") and bool(new)
            pos = self._clip_position(new, old_clip) if pure_insert else None
            if pos is not None:
                idx, length = pos
                self.last_wrong_range = (start + idx, start + idx + length)
                segment = wrong[start + idx:start + idx + length]
                offer = (f' Say "scratch that" and I will remove exactly the text that came '
                         f'from the clipboard ("{_short(segment, 40)}").')
            else:
                self.last_wrong_range = None
                offer = ' Press Ctrl+Z in the app to undo it.'
            self.events.append("write_field:wrong-text-arrived")
            raise WrongTextArrived(
                f"The wrong text from the clipboard arrived in the field instead of what I wrote — "
                f"it now reads \"{_short(wrong)}\".{offer}",
                wrong_text=(segment if pos is not None else wrong))
        # Words never appeared: leave Coda's words on the clipboard in case a late paste
        # still uses them; do not put the old clipboard back.
        self.events.append("write_field:paste-timeout-kept-clipboard")
        raise WriteRefused(
            f"The words never appeared in the field within {int(self.PASTE_WAIT_SECONDS)} seconds, "
            f"so I left them on the clipboard in case the app pastes them late (the old "
            f"clipboard was not put back). I did not touch anything else in the field.")

    def _paste_fallback(self, c, current: str, text: str) -> None:
        """Fallback for a field with no usable ValuePattern, and the only path for rich fields.

        Never replaces the whole document. A pure addition is pasted at the cursor (the
        cursor must be known and nothing selected). Any other change ("change X to Y",
        "make that", "scratch that", "undo that") is applied to one exact range only:
        the range is selected with a UIA TextPattern range, the selection is read back and
        must be exactly the expected words, the same field must still have focus, the
        clipboard check must pass, then the replacement is pasted or Delete is pressed,
        and the whole field is read back to confirm everything else is unchanged.
        """
        if current == text or same_text(current, text):
            return
        start, end, old, new = self._range_diff(current, text)
        if old == "":
            self._insert_only(c, current, new)
            return
        self._replace_range(c, current, start, end, old, new, text)

    def _insert_only(self, c, current: str, insertion: str) -> None:
        info = self._selection_info(c)
        if info is None:
            self.events.append("write_field:refused-selection-unknown")
            raise WriteRefused(
                "I can't check where the cursor is or whether text is selected in this "
                "field, so I won't paste. Nothing was written.")
        selected, offset, _end_off = info
        if selected:
            self.events.append("write_field:refused-selection")
            self._restore_caret(c, offset)
            raise WriteRefused(
                f'Some text is selected ("{_short(selected, 30)}"), so I won\'t paste over it. '
                f'Nothing was written. Click where you want the words, or press the Right '
                f'arrow to clear the selection, and try again.')
        wanted = current[:offset] + insertion + current[offset:]
        try:
            old_clip = self._clipboard_for_paste(insertion)
        except WriteRefused:
            self._restore_caret(c, offset)
            raise
        if not self._still_focused(c):
            self._restore_clipboard(old_clip, insertion)
            self.events.append("write_field:refused-focus-moved")
            self._restore_caret(c, offset)
            raise WriteRefused("The focus moved to another field before I could paste, so nothing was written.")
        try:
            self._paste_and_wait(c, current, wanted, insertion, old_clip)
        except WriteRefused:
            self._restore_caret(c, offset)
            raise

    def _replace_range(self, c, current: str, start: int, end: int,
                       old: str, new: str, text: str) -> None:
        info = self._selection_info(c)
        if info is None:
            self.events.append("write_field:refused-selection-unknown")
            raise WriteRefused(
                "I can't check where the cursor is or whether text is selected in this "
                "field, so nothing was changed.")
        selected, caret, _end_off = info
        if selected:
            self.events.append("write_field:refused-selection")
            self._restore_caret(c, caret)
            raise WriteRefused(
                f'Some text is selected ("{_short(selected, 30)}"), so I won\'t paste over it. '
                f'Nothing was written. Click where you want the words, or press the Right '
                f'arrow to clear the selection, and try again.')
        if (start == 0 and end == len(current) and current and new != ""
                and not self.allow_whole_replace):
            self.events.append("write_field:refused-replace")
            self._restore_caret(c, caret)
            raise WriteRefused(
                "That change would need replacing the whole document, which may have "
                "formatting, tables or pictures, so nothing was changed. Press Ctrl+Z in "
                "the app if you need to undo the last paste.")
        if not self._still_focused(c):
            self.events.append("write_field:refused-focus-moved")
            self._restore_caret(c, caret)
            raise WriteRefused("The focus moved to another field before I wrote, so nothing was written.")
        if not self._select_text_range(c, start, end, old):
            self.events.append("write_field:refused-select")
            self._restore_caret(c, caret)
            raise WriteRefused("I couldn't select those words in the field, so nothing was changed.")
        if not self._selection_matches(c, old, start, end) or not self._still_focused(c):
            self.events.append("write_field:refused-selection-check")
            self._restore_caret(c, caret)
            raise WriteRefused(
                "I couldn't select exactly those words in the field, so nothing was changed.")
        if new == "":
            try:
                if not self._still_focused(c):
                    raise WriteRefused("The focus moved to another field before I could delete, so nothing was written.")
                send_delete()
                time.sleep(0.2)
                self._write_check(c, current, text)
            except WriteRefused:
                self._restore_caret(c, caret)
                raise
            self.last_write_method = "delete"
            return
        if not self._selection_matches(c, old, start, end) or not self._still_focused(c):
            self.events.append("write_field:refused-focus-moved")
            self._restore_caret(c, caret)
            raise WriteRefused(
                "The selection or the focused field changed before I could paste, so nothing was written.")
        try:
            old_clip = self._clipboard_for_paste(new)
        except WriteRefused:
            self._restore_caret(c, caret)
            raise
        try:
            self._paste_and_wait(c, current, text, new, old_clip)
        except WriteRefused:
            self._restore_caret(c, caret)
            raise

    # -- controls ---------------------------------------------------------------
    def list_controls(self) -> list[Control]:
        if self._auto is None:
            return []
        c = self._focused()
        if c is None:
            return []
        top = self._top(c)
        found: list[Control] = []
        objs: dict[str, object] = {}
        self._by_id = {}
        self._by_identity = {}
        counter = {"n": 0}
        budget = {"n": 0}

        def walk(ctrl, depth: int) -> None:
            if depth > 7 or budget["n"] > 400:
                return
            budget["n"] += 1
            try:
                kids = ctrl.GetChildren()
            except Exception:
                kids = []
            for k in kids:
                try:
                    name = (k.Name or "").strip()
                except Exception:
                    name = ""
                try:
                    tname = k.ControlTypeName
                except Exception:
                    tname = ""
                if name and tname in _KIND_MAP:
                    counter["n"] += 1
                    cid = f"uia-{counter['n']}"
                    self._by_id[cid] = k
                    objs[cid] = k
                    ident = self._control_identity(k)
                    if ident:
                        self._by_identity[ident] = k
                    found.append(Control(id=cid, name=name, kind=_KIND_MAP[tname],
                                         verb=_verb_for_name(name),
                                         window=self._window_key(k), native_name=name,
                                         identity=ident))
                walk(k, depth + 1)

        walk(top, 0)
        # Same-named buttons in one window: read the row each one sits in so the gate
        # question can name it ("Delete 2, in row Invoice 14?") and the hold can re-check it.
        groups: dict[tuple[str, str], list[Control]] = {}
        for c in found:
            groups.setdefault((c.window, c.native_name.lower()), []).append(c)
        for grp in groups.values():
            if len(grp) > 1:
                for c in grp:
                    c.context = self._row_context(objs.get(c.id))
        return number_duplicate_names(found)

    _ROW_TYPES = ("ListItemControl", "DataItemControl", "TreeItemControl", "RowControl")

    def _row_context(self, k) -> str:
        """Text of the list/table row a control sits in; '' when it cannot be read."""
        if k is None:
            return ""
        try:
            cur = k.GetParentControl()
        except Exception:
            return ""
        for _ in range(8):
            if cur is None:
                break
            try:
                tname = cur.ControlTypeName or ""
            except Exception:
                tname = ""
            if tname in self._ROW_TYPES:
                name = self._control_name(cur)
                if not name:
                    name = self._row_text(cur, 0)
                return " ".join(name.split())     # full row text; shortened only when spoken
            try:
                cur = cur.GetParentControl()
            except Exception:
                break
        return ""

    def _row_text(self, node, depth: int) -> str:
        if depth > 4:
            return ""
        try:
            kids = node.GetChildren()
        except Exception:
            return ""
        parts: list[str] = []
        for ch in kids:
            try:
                t = ch.ControlTypeName or ""
            except Exception:
                t = ""
            nm = self._control_name(ch)
            if nm and t not in ("ButtonControl", "SplitButtonControl", "CheckBoxControl"):
                parts.append(nm)
            sub = self._row_text(ch, depth + 1)
            if sub:
                parts.append(sub)
        return " ".join(p for p in parts if p)

    def invoke_control(self, ctrl: Control) -> str:
        if ctrl.identity:
            obj = self._by_identity.get(ctrl.identity)
            if obj is None:
                raise ActionFailed(
                    f'Cancelled: "{ctrl.name}" is no longer the same control '
                    f'(it is missing or changed). Nothing was clicked.')
        else:
            obj = self._by_id.get(ctrl.id)
            if obj is None:
                raise ActionFailed(f'"{ctrl.name}" is no longer on screen.')
        expected = ctrl.native_name or ctrl.name
        now_name = self._control_name(obj)
        if now_name != expected:
            raise ActionFailed(
                f'Cancelled: the control at that spot is now "{now_name or "unnamed"}", '
                f'not "{expected}". Nothing was clicked.')
        now_win = self._window_key(obj)
        if now_win != ctrl.window:
            raise ActionFailed(
                f'Cancelled: "{ctrl.name}" is now in "{now_win or "another window"}", '
                f'not "{ctrl.window or "the original window"}". Nothing was clicked.')
        try:
            obj.Click()
        except Exception as e:  # pragma: no cover - depends on the live desktop
            raise ActionFailed(f'Could not click "{ctrl.name}": {e}')
        return ctrl.done or f'Clicked "{ctrl.name}"'

    def undo_control(self, ctrl: Control) -> str:
        return f'"{ctrl.name}" cannot be undone inside this app.'

    def focus_field(self, name: str) -> bool:
        if self._auto is None:
            return False
        c = self._focused()
        if c is None:
            return False
        top = self._top(c)
        want = (name or "").strip().lower().rstrip(" field").strip()
        found = {"ok": False}
        budget = {"n": 0}

        def walk(ctrl, depth: int) -> None:
            if found["ok"] or depth > 7 or budget["n"] > 400:
                return
            budget["n"] += 1
            try:
                kids = ctrl.GetChildren()
            except Exception:
                kids = []
            for k in kids:
                if found["ok"]:
                    return
                try:
                    tname = k.ControlTypeName
                    nm = (k.Name or "").strip().lower()
                except Exception:
                    tname, nm = "", ""
                if tname in ("EditControl", "DocumentControl") and nm and want and want in nm:
                    try:
                        k.SetFocus()
                        found["ok"] = True
                        return
                    except Exception:
                        pass
                walk(k, depth + 1)

        walk(top, 0)
        return found["ok"]

    def speak(self, text: str) -> None:
        try:
            import comtypes.client as cc
            voice = cc.CreateObject("SAPI.SpVoice")
            voice.Speak(text, 1)  # 1 = asynchronous
        except Exception:
            self.events.append("speak-unavailable")
