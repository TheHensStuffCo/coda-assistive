"""Round-5 live checks on Windows with throwaway text only.

Run:  python scripts/windows_round5_check.py <classic|rich|word|web>

  classic : a classic multi-line Win32 Edit text box (plain text, CRLF + trailing break)
  rich    : a RichEdit (RICHEDIT50W) text box with bold formatting
  word    : Microsoft Word on the throwaway rich .docx (bold heading, table, picture)
  web     : a contenteditable web editor in an isolated Chrome profile

Items checked in real apps: line breaks kept and undo exact; rich fields never use
SetValue and keep their formatting; selected text is refused; a mid-cursor insert lands
at the cursor and leaves the rest unchanged; Ctrl+Z is offered / works for a paste.
No email account is used and no user document is touched.
"""
import ctypes
import json
import os
import shutil
import subprocess
import sys
import time
from ctypes import wintypes
from pathlib import Path

sys.dont_write_bytecode = True          # no __pycache__ in scripts/ (keeps the repo clean)
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "src"))
sys.path.insert(0, str(HERE))

notepad_style = None
from windows_live_check import activate, send_ctrl_end, user32, kernel32   # noqa: E402

from coda_assistive.app import CodaApp                                     # noqa: E402
from coda_assistive.platform.base import FieldUnreadable, WriteRefused     # noqa: E402
from coda_assistive.platform.windows import WindowsAdapter                 # noqa: E402

DIR = Path(os.environ.get("TEMP", "/tmp")) / "coda-win-check"
WORD_EXE = r"C:\Program Files\Microsoft Office\root\Office16\WINWORD.EXE"
CHROME_EXE = r"C:\Program Files\Google\Chrome\Application\chrome.exe"

VK_RETURN, VK_SHIFT, VK_CONTROL = 0x0D, 0x10, 0x11
VK_END, VK_HOME, VK_LEFT, VK_RIGHT = 0x23, 0x24, 0x25, 0x27
VK_S = 0x53
KEY_UP = 0x0002


# ----------------------------------------------------------------- helpers
def key(vk, *mods):
    for m in mods:
        user32.keybd_event(m, 0, 0, 0)
    user32.keybd_event(vk, 0, 0, 0)
    user32.keybd_event(vk, 0, KEY_UP, 0)
    for m in reversed(mods):
        user32.keybd_event(m, 0, KEY_UP, 0)
    time.sleep(0.08)


def wait_top(auto, needle, timeout=25):
    t0 = time.time()
    while time.time() - t0 < timeout:
        try:
            for w in auto.GetRootControl().GetChildren():
                try:
                    if needle.lower() in (w.Name or "").lower():
                        return w
                except Exception:
                    continue
        except Exception:
            pass
        time.sleep(0.4)
    return None


def window_title(auto, needle):
    w = wait_top(auto, needle, 1)
    return w.Name if w is not None else None


def bring_foreground(auto, title_needle, timeout=8.0):
    top = wait_top(auto, title_needle, 15)
    if top is None:
        return None, False
    hwnd = int(top.NativeWindowHandle)
    for _ in range(8):
        activate(hwnd)
        time.sleep(0.7)
        if int(user32.GetForegroundWindow()) == hwnd:
            return top, True
    return top, False


def find_writable(a, top):
    out = []

    def walk(c, depth=0):
        if depth > 12:
            return
        try:
            if a._field_state(c) == "writable":
                out.append(c)
        except Exception:
            pass
        try:
            kids = c.GetChildren()
        except Exception:
            kids = []
        for k in kids:
            walk(k, depth + 1)

    walk(top)
    return out


def desc(c):
    if c is None:
        return "None"
    try:
        return (f"{getattr(c, 'ControlTypeName', '?')} class={getattr(c, 'ClassName', '?')!r} "
                f"name={getattr(c, 'Name', '')!r}")
    except Exception:
        return str(c)


def focus_field(a, fld, tries=6):
    fc = None
    for _ in range(tries):
        try:
            fld.SetFocus()
        except Exception as e:
            print("  SetFocus error:", e)
        time.sleep(0.8)
        fc = a._focused()
        try:
            same = (fc is not None
                    and getattr(fc, "ControlTypeName", "") == getattr(fld, "ControlTypeName", "") and
                    getattr(fc, "ProcessId", None) == getattr(fld, "ProcessId", None))
        except Exception:
            same = False
        if same:
            break
    fc = a._focused()
    print("  focused:", desc(fc), "| state:", a._field_state(fc) if fc is not None else None,
          "| rich:", a._is_rich_field(fc) if fc is not None else None)
    return fc


def window_text(hwnd):
    try:
        buf = ctypes.create_unicode_buffer(256)
        user32.GetWindowTextW(wintypes.HWND(hwnd), buf, 256)
        return buf.value
    except Exception:
        return "?"


def ours(a, hwnd, fld) -> bool:
    """Foreground is our test window AND the focused control is still our field."""
    try:
        if int(user32.GetForegroundWindow()) != int(hwnd):
            return False
        fc = a._focused()
        if fc is None:
            return False
        if getattr(fc, "ProcessId", None) != getattr(fld, "ProcessId", None):
            return False
        return a._control_identity(fc) == a._control_identity(fld)
    except Exception:
        return False


def guard(a, hwnd, fld, label) -> bool:
    if ours(a, hwnd, fld):
        return True
    fg = None
    try:
        fg = window_text(user32.GetForegroundWindow())
    except Exception:
        pass
    print(f"  STOPPED before {label}: focus is not on our test window any more (foreground: {fg!r}); "
          f"nothing more was sent")
    return False


def safe_key(a, hwnd, fld, vk, *mods):
    if not guard(a, hwnd, fld, f"key {hex(vk)}"):
        return False
    key(vk, *mods)
    return True


def start_app(a, hwnd, fld):
    if not guard(a, hwnd, fld, "starting Coda"):
        return None
    try:
        return CodaApp(a)
    except Exception as e:
        print("  CodaApp start error:", e)
        return None


def say(app, a, hwnd, fld, utterance):
    if not guard(a, hwnd, fld, f"dictation {utterance!r}"):
        return None
    r = app.handle(utterance)
    print(f"  handle({utterance!r}) ->", r.kind, "|", r.message, "| method:", a.last_write_method)
    return r


def inserted_part(before, after):
    """(offset, inserted_text) when after is before with one contiguous insertion."""
    n = len(before)
    if len(after) <= n:
        return None
    i = 0
    while i < n and before[i] == after[i]:
        i += 1
    j = 0
    while j < n - i and before[n - 1 - j] == after[len(after) - 1 - j]:
        j += 1
    if i + j != n:
        return None
    return i, after[i:len(after) - j]


def rest_unchanged(before, after, off, ins):
    return after[:off] == before[:off] and after[off + len(ins):] == before[off:]


def caret_info(a, c):
    try:
        return a._selection_info(c)
    except Exception as e:
        return f"error: {e}"


def move_caret(a, c, target, start_key=(VK_HOME, VK_CONTROL), hwnd=None, fld=None):
    """Move the caret to about `target` (TextPattern offset) using arrow keys (guarded)."""
    if hwnd is not None and not guard(a, hwnd, fld, "caret move"):
        return None
    if start_key:
        key(*start_key)
    time.sleep(0.3)
    info = a._selection_info(c)
    if info is None:
        return None
    off = info[1]
    for _ in range(400):
        if off >= target:
            break
        if hwnd is not None and not guard(a, hwnd, fld, "caret step"):
            return None
        key(VK_RIGHT)
        info = a._selection_info(c)
        if info is None:
            return None
        off = info[1]
    return a._selection_info(c)


# ------------------------------------------------------- classic text box
def flow_classic():
    import win_textbox_app as box
    top_hwnd, edit_hwnd = box.run_in_thread("classic")
    a = WindowsAdapter()
    auto = a._auto
    top, ok = bring_foreground(auto, "Coda classic text box")
    print("[classic] window:", top.Name if top else None, "| foreground:", ok)
    if top is None or not ok:
        return
    fields = find_writable(a, top)
    print("  writable fields:", [desc(f) for f in fields])
    if not fields:
        return
    fld = fields[0]
    focus_field(a, fld)
    if not guard(a, top_hwnd, fld, "reading the field"):
        box.user32.PostMessageW(top_hwnd, 0x0010, 0, 0)
        return
    before = a.read_field()
    print("  read before:", repr(before))
    app = start_app(a, top_hwnd, fld)
    if app is None:
        box.user32.PostMessageW(top_hwnd, 0x0010, 0, 0)
        return
    print("  app.doc raw == field raw:", app.doc.text == before)
    r = say(app, a, top_hwnd, fld, "world")
    mid = a.read_field()
    print("  read after:", repr(mid))
    print("  CRLF kept:", "\r\n" in mid, "| trailing break kept:", mid.endswith("\r\n"))
    r2 = say(app, a, top_hwnd, fld, "undo that")
    after_undo = a.read_field()
    print("  read after undo:", repr(after_undo))
    print("  undo exact:", after_undo == before)
    r3 = say(app, a, top_hwnd, fld, "second line")
    print("  read:", repr(a.read_field()))
    box.user32.PostMessageW(top_hwnd, 0x0010, 0, 0)      # WM_CLOSE
    time.sleep(0.4)


# ---------------------------------------------------------- rich text box
def flow_rich():
    import win_textbox_app as box
    top_hwnd, edit_hwnd = box.run_in_thread("rich")
    a = WindowsAdapter()
    auto = a._auto
    top, ok = bring_foreground(auto, "Coda rich text box")
    print("[rich] window:", top.Name if top else None, "| foreground:", ok)
    if top is None or not ok:
        return
    fields = find_writable(a, top)
    print("  writable fields:", [desc(f) for f in fields])
    if not fields:
        return
    fld = fields[0]
    fc = focus_field(a, fld)
    print("  is rich field:", a._is_rich_field(fc))
    if not guard(a, top_hwnd, fld, "reading the field"):
        box.user32.PostMessageW(top_hwnd, 0x0010, 0, 0)
        return
    before = a.read_field()
    print("  read before:", repr(before))
    b0 = box.BOLD_RANGE[0]
    print("  bold before: bold char =", box.char_bold(edit_hwnd, b0),
          "| plain char =", box.char_bold(edit_hwnd, 1))
    if not safe_key(a, top_hwnd, fld, VK_END, VK_CONTROL):
        box.user32.PostMessageW(top_hwnd, 0x0010, 0, 0)
        return
    time.sleep(0.4)
    info = caret_info(a, fld)
    print("  caret after ctrl+end:", info, "| len:", len(before))
    if info and info[1] >= len(before):
        safe_key(a, top_hwnd, fld, VK_LEFT)
        time.sleep(0.2)
        print("  caret moved before the final break:", caret_info(a, fld))
    app = start_app(a, top_hwnd, fld)
    if app is None:
        box.user32.PostMessageW(top_hwnd, 0x0010, 0, 0)
        return
    print("  app.doc raw == field raw:", app.doc.text == before)
    r = say(app, a, top_hwnd, fld, "extra words")
    if r is None:
        box.user32.PostMessageW(top_hwnd, 0x0010, 0, 0)
        return
    after = a.read_field()
    print("  read after:", repr(after))
    ins = inserted_part(before, after)
    print("  inserted:", ins, "| rest unchanged:",
          rest_unchanged(before, after, ins[0], ins[1]) if ins else None)
    print("  bold after paste (bold char, plain char):", box.char_bold(edit_hwnd, b0),
          box.char_bold(edit_hwnd, 1), "| lines kept:", after.count("\r") == before.count("\r"))
    if not safe_key(a, top_hwnd, fld, 0x5A, VK_CONTROL):
        box.user32.PostMessageW(top_hwnd, 0x0010, 0, 0)
        return
    time.sleep(0.5)
    after_undo = a.read_field()
    print("  Ctrl+Z in app -> read:", repr(after_undo), "| back to before:", after_undo == before)
    print("  bold after undo:", box.char_bold(edit_hwnd, b0))
    # selection refusal (select a real range directly in the control)
    if not guard(a, top_hwnd, fld, "selection test"):
        box.user32.PostMessageW(top_hwnd, 0x0010, 0, 0)
        return
    box.set_sel(edit_hwnd, box.BOLD_RANGE[0], box.BOLD_RANGE[1])
    time.sleep(0.3)
    print("  selection info:", caret_info(a, fld))
    before_sel = a.read_field()
    r2 = say(app, a, top_hwnd, fld, "word")
    if r2 is None:
        box.user32.PostMessageW(top_hwnd, 0x0010, 0, 0)
        return
    after_sel = a.read_field()
    print("  field unchanged after refusal:", after_sel == before_sel, "|", repr(after_sel))
    box.set_sel(edit_hwnd, 0, 0)                   # clear the selection, caret at start
    time.sleep(0.3)
    print("  selection cleared:", caret_info(a, fld))
    # mid-cursor insert on the last line
    if not guard(a, top_hwnd, fld, "mid-cursor test"):
        box.user32.PostMessageW(top_hwnd, 0x0010, 0, 0)
        return
    cpt = box.cp_text(edit_hwnd)
    target = cpt.find("three")
    if target > 0:
        box.set_sel(edit_hwnd, target, target)
        time.sleep(0.3)
        info = caret_info(a, fld)
        print("  caret for mid insert:", info, "| cp target:", target)
        cur = a.read_field()
        off = info[1] if info else len(cur)
        r3 = say(app, a, top_hwnd, fld, "middle")
        if r3 is not None:
            after_mid = a.read_field()
            print("  read after mid:", repr(after_mid))
            ins3 = inserted_part(cur, after_mid)
            print("  inserted:", ins3, "| at caret:", ins3[0] == off if ins3 else None,
                  "| rest unchanged:", rest_unchanged(cur, after_mid, ins3[0], ins3[1]) if ins3 else None)
            print("  bold still bold after mid insert:", box.char_bold(edit_hwnd, b0),
                  "| plain still plain:", box.char_bold(edit_hwnd, 1))
            if safe_key(a, top_hwnd, fld, 0x5A, VK_CONTROL):
                time.sleep(0.5)
                print("  Ctrl+Z after mid insert -> back:", a.read_field() == cur)
    box.user32.PostMessageW(top_hwnd, 0x0010, 0, 0)
    time.sleep(0.4)


# ------------------------------------------------------------------- Word
def docx_format(path):
    from docx import Document
    d = Document(str(path))
    bold = [r.text for p in d.paragraphs for r in p.runs if r.bold]
    return {
        "paragraphs": [p.text for p in d.paragraphs],
        "bold_runs": bold,
        "tables": len(d.tables),
        "table_rows": [len(t.rows) for t in d.tables],
        "table_cells": [[c.text for c in row.cells] for t in d.tables for row in t.rows],
        "inline_shapes": len(d.inline_shapes),
    }


def word_running():
    r = subprocess.run(["tasklist", "/FI", "IMAGENAME eq WINWORD.EXE"],
                       capture_output=True, text=True)
    return "WINWORD.EXE" in r.stdout


def flow_word():
    doc = DIR / "throwaway-rich.docx"
    if not doc.exists():
        print("throwaway doc missing; run scripts/win_make_throwaway.py first")
        return
    if word_running():
        print("[word] WINWORD.EXE is already running (possibly the user's own Word); not touching it.")
        return
    before_fmt = docx_format(doc)
    print("[word] docx before:", json.dumps(before_fmt))
    p = subprocess.Popen([WORD_EXE, str(doc)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    a = WindowsAdapter()
    auto = a._auto
    top, ok = bring_foreground(auto, "throwaway-rich", timeout=15)
    print("[word] window:", top.Name if top else None, "| foreground:", ok)
    if top is None or not ok:
        print("  could not foreground the Word window; nothing touched")
        return
    hwnd = int(top.NativeWindowHandle)
    app_pid = top.ProcessId
    fields = [f for f in find_writable(a, top) if getattr(f, "ControlTypeName", "") == "DocumentControl"]
    print("  document fields:", [desc(f) for f in fields])
    if not fields:
        return
    fld = fields[0]
    fc = focus_field(a, fld)
    if fc is None or getattr(fc, "ProcessId", None) != app_pid:
        print("  focus is not in Word; nothing touched")
        return
    if not guard(a, hwnd, fld, "ctrl+end"):
        return
    send_ctrl_end()
    time.sleep(0.4)
    if not guard(a, hwnd, fld, "reading the field"):
        return
    before = a.read_field()
    print("  read before: len", len(before), "tail", repr(before[-70:]))
    print("  CR present:", "\r" in before)
    app = start_app(a, hwnd, fld)
    if app is None:
        return
    print("  app raw == field raw:", app.doc.text == before)
    r = say(app, a, hwnd, fld, "coda added")
    if r is None:
        return
    after = a.read_field()
    print("  read after: len", len(after), "tail", repr(after[-90:]))
    ins = inserted_part(before, after)
    print("  inserted:", ins, "| rest unchanged:",
          rest_unchanged(before, after, ins[0], ins[1]) if ins else None)
    if safe_key(a, hwnd, fld, VK_S, VK_CONTROL):
        time.sleep(2.0)
        after_fmt = docx_format(doc)
        print("  docx after:", json.dumps(after_fmt))
        print("  bold kept:", before_fmt["bold_runs"] == after_fmt["bold_runs"],
              "| table kept:", before_fmt["tables"] == after_fmt["tables"]
              and before_fmt["table_rows"] == after_fmt["table_rows"],
              "| picture kept:", before_fmt["inline_shapes"] == after_fmt["inline_shapes"])
    if not safe_key(a, hwnd, fld, 0x5A, VK_CONTROL):
        return
    time.sleep(0.6)
    after_undo = a.read_field()
    print("  Ctrl+Z in Word -> back to before:", after_undo == before)
    r_undo = say(app, a, hwnd, fld, "undo that")
    if r_undo is None:
        return
    if not safe_key(a, hwnd, fld, VK_HOME, VK_CONTROL):
        return
    time.sleep(0.3)
    for _ in range(3):
        if not safe_key(a, hwnd, fld, VK_RIGHT, VK_SHIFT):
            return
    print("  selection info:", caret_info(a, fld))
    before_sel = a.read_field()
    r_sel = say(app, a, hwnd, fld, "word")
    if r_sel is None:
        return
    print("  field unchanged after refusal:", a.read_field() == before_sel)
    if not safe_key(a, hwnd, fld, VK_RIGHT):
        return
    time.sleep(0.3)
    print("  selection cleared:", caret_info(a, fld))
    cur = a.read_field()
    target = cur.find("End of throwaway")
    if target > 0:
        info = move_caret(a, fld, target, start_key=(VK_HOME, VK_CONTROL), hwnd=hwnd, fld=fld)
        print("  caret for mid insert:", info, "target:", target)
        if info is not None:
            cur = a.read_field()
            off = info[1]
            r_mid = say(app, a, hwnd, fld, "middle")
            if r_mid is not None:
                after_mid = a.read_field()
                print("  read after mid: len", len(after_mid), "tail", repr(after_mid[-80:]))
                ins3 = inserted_part(cur, after_mid)
                print("  inserted:", ins3, "| at caret:", ins3[0] == off if ins3 else None,
                      "| rest unchanged:", rest_unchanged(cur, after_mid, ins3[0], ins3[1]) if ins3 else None)
                if safe_key(a, hwnd, fld, 0x5A, VK_CONTROL):
                    time.sleep(0.5)
                    print("  Ctrl+Z after mid insert -> back:", a.read_field() == cur)
    if safe_key(a, hwnd, fld, VK_S, VK_CONTROL):
        time.sleep(2.0)
        final_fmt = docx_format(doc)
        print("  final docx bold kept:", final_fmt["bold_runs"] == before_fmt["bold_runs"],
              "| table kept:", final_fmt["table_rows"] == before_fmt["table_rows"],
              "| picture kept:", final_fmt["inline_shapes"] == before_fmt["inline_shapes"])
        print("  final paragraphs head:", final_fmt["paragraphs"][:2], "| last:", final_fmt["paragraphs"][-1:])
    try:
        wp = top.GetWindowPattern()
        wp.Close()
    except Exception as e:
        print("  close error:", e)
    time.sleep(1.2)
    from windows_live_check import _click_dont_save
    print("  save dialog:", _click_dont_save(auto))
    time.sleep(1.0)
    if word_running():
        subprocess.run(["taskkill", "/PID", str(app_pid), "/T", "/F"],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


# -------------------------------------------------------------------- web
def chrome_pids_for(profile_dir):
    ps = ("Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -like '*"
          + str(profile_dir).replace("'", "''") + "*' } | Select-Object -ExpandProperty ProcessId")
    r = subprocess.run(["powershell", "-NoProfile", "-Command", ps],
                       capture_output=True, text=True)
    out = []
    for line in r.stdout.split():
        if line.strip().isdigit():
            out.append(int(line.strip()))
    return out


def kill_chrome_profile(profile_dir):
    for pid in chrome_pids_for(profile_dir):
        if pid != os.getpid():
            subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def flow_web():
    page = DIR / "throwaway-web.html"
    if not page.exists():
        print("throwaway web page missing; run scripts/win_make_throwaway.py first")
        return
    profile = DIR / ("chrome-profile-web-" + str(int(time.time())))
    p = subprocess.Popen([CHROME_EXE, "--user-data-dir=" + str(profile), "--no-first-run",
                          "--no-default-browser-check", "--new-window", page.as_uri()],
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    a = WindowsAdapter()
    auto = a._auto
    top, ok = bring_foreground(auto, "Coda web editor")
    print("[web] window:", top.Name if top else None, "| foreground:", ok)
    if top is None or not ok:
        kill_chrome_profile(profile)
        return
    hwnd = int(top.NativeWindowHandle)
    app_pid = top.ProcessId
    title0 = window_title(auto, "Coda web editor")
    print("  tab title:", title0)
    fields = find_writable(a, top)
    print("  writable fields:", len(fields))
    for f in fields[:8]:
        print("   ", desc(f))
    target = None
    for f in fields:
        if "throwaway web editor" in (getattr(f, "Name", "") or "").lower():
            target = f
            break
    if target is None:
        docs = [f for f in fields if getattr(f, "ControlTypeName", "") == "DocumentControl"]
        target = docs[0] if docs else (fields[0] if fields else None)
    if target is None:
        print("  no writable field; nothing touched")
        kill_chrome_profile(profile)
        return
    fc = focus_field(a, target)
    if fc is None or getattr(fc, "ProcessId", None) != app_pid:
        print("  focus is not in the Chrome window; nothing touched")
        kill_chrome_profile(profile)
        return
    if not guard(a, hwnd, target, "reading the field"):
        kill_chrome_profile(profile)
        return
    try:
        before = a.read_field()
    except FieldUnreadable as e:
        print("  read_field: FieldUnreadable:", e)
        kill_chrome_profile(profile)
        return
    print("  read before:", repr(before))
    print("  is rich field:", a._is_rich_field(fc), "| top class:", getattr(a._top(fc), "ClassName", None))
    if not safe_key(a, hwnd, target, VK_END, VK_CONTROL):
        kill_chrome_profile(profile)
        return
    time.sleep(0.4)
    print("  caret after ctrl+end:", caret_info(a, target))
    app = start_app(a, hwnd, target)
    if app is None:
        kill_chrome_profile(profile)
        return
    print("  app.doc raw == field raw:", app.doc.text == before)
    r = say(app, a, hwnd, target, "from coda")
    if r is None:
        kill_chrome_profile(profile)
        return
    after = a.read_field()
    print("  read after:", repr(after))
    ins = inserted_part(before, after)
    print("  inserted:", ins, "| rest unchanged:",
          rest_unchanged(before, after, ins[0], ins[1]) if ins else None)
    title1 = window_title(auto, "Coda web editor")
    print("  tab title after:", title1)
    print("  formatting after: bold=", "bold=1" in (title1 or ""), "| title before:", title0)
    if not safe_key(a, hwnd, target, 0x5A, VK_CONTROL):
        kill_chrome_profile(profile)
        return
    time.sleep(0.6)
    after_undo = a.read_field()
    print("  Ctrl+Z in Chrome -> read:", repr(after_undo), "| back to before:", after_undo == before)
    print("  tab title after undo:", window_title(auto, "Coda web editor"))
    if not safe_key(a, hwnd, target, 0x41, VK_CONTROL):
        kill_chrome_profile(profile)
        return
    time.sleep(0.4)
    print("  selection info after ctrl+a:", caret_info(a, target))
    r_sel = say(app, a, hwnd, target, "more")
    if r_sel is None:
        kill_chrome_profile(profile)
        return
    try:
        print("  field unchanged after refusal:", a.read_field() == before)
    except Exception as e:
        print("  read after refusal error:", e)
    if not safe_key(a, hwnd, target, VK_RIGHT):
        kill_chrome_profile(profile)
        return
    time.sleep(0.3)
    print("  selection cleared:", caret_info(a, target))
    cur = a.read_field()
    target_pos = cur.find("tail")
    if target_pos > 0:
        info = move_caret(a, target, target_pos, start_key=(VK_HOME, VK_CONTROL), hwnd=hwnd, fld=target)
        print("  caret for mid insert:", info, "target:", target_pos)
        if info is not None:
            cur = a.read_field()
            off = info[1]
            r_mid = say(app, a, hwnd, target, "middle")
            if r_mid is not None:
                after_mid = a.read_field()
                print("  read after mid:", repr(after_mid))
                ins3 = inserted_part(cur, after_mid)
                print("  inserted:", ins3, "| at caret:", ins3[0] == off if ins3 else None,
                      "| rest unchanged:", rest_unchanged(cur, after_mid, ins3[0], ins3[1]) if ins3 else None)
                print("  tab title after mid:", window_title(auto, "Coda web editor"))
                if safe_key(a, hwnd, target, 0x5A, VK_CONTROL):
                    time.sleep(0.5)
                    print("  Ctrl+Z after mid -> back:", a.read_field() == cur)
    kill_chrome_profile(profile)
    print("[web] done, chrome profile processes closed")


if __name__ == "__main__":
    which = sys.argv[1] if len(sys.argv) > 1 else "classic"
    {"classic": flow_classic, "rich": flow_rich, "word": flow_word, "web": flow_web}[which]()
